from django.db import transaction
from django.db.models import Count, Q
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet, ModelViewSet

from core.models import Aviso, Matricula, Turma
from core.models.turma import gerar_codigo
from core.notas import config_turma, notas_da_turma, salvar_periodos
from core.permissions import exigir_professor
from core.serializers import AvisoSerializer, EntrarTurmaSerializer, MatriculaSerializer, TurmaSerializer


class TurmaViewSet(ModelViewSet):
    """Turmas do usuário logado (como professor ou aluno)."""

    serializer_class = TurmaSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        qs = (
            Turma.objects
            .filter(id__in=Matricula.objects.filter(usuario=self.request.user).values('turma_id'))
            .select_related('dono')
            .annotate(num_alunos=Count('matriculas', filter=Q(matriculas__papel=Matricula.Papel.ALUNO)))
        )
        arquivadas = self.request.query_params.get('arquivadas')
        if self.action == 'list' and arquivadas not in {'1', 'true'}:
            qs = qs.filter(arquivada=False)
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        turma = serializer.save(dono=self.request.user)
        Matricula.objects.create(turma=turma, usuario=self.request.user, papel=Matricula.Papel.PROFESSOR)

    def perform_update(self, serializer):
        exigir_professor(self.request.user, serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        if instance.dono_id != self.request.user.id:
            raise PermissionDenied('Só quem criou a turma pode apagá-la.')
        instance.delete()

    @extend_schema(
        summary='Entrar em uma turma pelo código', request=EntrarTurmaSerializer, responses={200: TurmaSerializer}
    )
    @action(detail=False, methods=['post'])
    def entrar(self, request):
        entrada = EntrarTurmaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        codigo = entrada.validated_data['codigo']
        turma = Turma.objects.filter(codigo=codigo, arquivada=False).first()
        if turma is None:
            raise ValidationError({'codigo': 'Nenhuma turma com esse código.'})
        if turma.papel_de(request.user) is None:
            if not turma.aceita_novos:
                raise ValidationError({'codigo': 'Essa turma não está aceitando novos alunos.'})
            Matricula.objects.create(turma=turma, usuario=request.user, papel=Matricula.Papel.ALUNO)
        return Response(TurmaSerializer(turma, context=self.get_serializer_context()).data)

    @extend_schema(summary='Sair da turma')
    @action(detail=True, methods=['post'])
    def sair(self, request, pk=None):
        turma = self.get_object()
        if turma.dono_id == request.user.id:
            raise ValidationError('Quem criou a turma não pode sair dela. Arquive ou apague a turma.')
        turma.matriculas.filter(usuario=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(summary='Gerar um novo código de entrada', responses={200: TurmaSerializer})
    @action(detail=True, methods=['post'], url_path='novo-codigo')
    def novo_codigo(self, request, pk=None):
        turma = self.get_object()
        exigir_professor(request.user, turma)
        turma.codigo = gerar_codigo()
        turma.save(update_fields=['codigo', 'atualizado_em'])
        return Response(TurmaSerializer(turma, context=self.get_serializer_context()).data)

    @extend_schema(summary='Convidar pessoas cadastradas por e-mail')
    @action(detail=True, methods=['post'])
    def convidar(self, request, pk=None):
        from core.views.comunicacao import convidar_por_email  # noqa: PLC0415 (evita import circular)

        turma = self.get_object()
        exigir_professor(request.user, turma)
        emails = request.data.get('emails') or []
        if isinstance(emails, str):
            emails = emails.replace(';', ',').replace('\n', ',').split(',')
        if not emails:
            raise ValidationError({'emails': 'Informe ao menos um e-mail.'})
        return Response(convidar_por_email(turma, request.user, emails))

    @extend_schema(summary='Pessoas da turma', responses={200: MatriculaSerializer(many=True)})
    @action(detail=True, methods=['get'])
    def pessoas(self, request, pk=None):
        turma = self.get_object()
        matriculas = turma.matriculas.select_related('usuario')
        return Response(MatriculaSerializer(matriculas, many=True).data)

    @extend_schema(summary='Resumo de uma pessoa na turma (cartão de perfil)')
    @action(detail=True, methods=['get'], url_path=r'pessoas/(?P<usuario_id>\d+)/resumo')
    def resumo_pessoa(self, request, pk=None, usuario_id=None):
        """Dados básicos de quem está na turma. Números de entregas só para o professor (ou a própria pessoa)."""
        from core.models import Atividade, Entrega, Mensagem  # noqa: PLC0415

        turma = self.get_object()
        matricula = turma.matriculas.select_related('usuario').filter(usuario_id=usuario_id).first()
        if matricula is None:
            raise ValidationError('Essa pessoa não está na turma.')
        u = matricula.usuario
        sou_professor = turma.eh_professor(request.user)
        eu = u.id == request.user.id
        dados = {
            'id': u.id,
            'nome': u.name or u.email.split('@')[0],
            'email': u.email if (sou_professor or eu or matricula.papel == Matricula.Papel.PROFESSOR) else '',
            'foto': u.foto,
            'capa': u.capa,
            'bio': u.bio,
            'papel': matricula.papel,
            'dono': u.id == turma.dono_id,
            'entrou_em': matricula.criado_em,
            'mensagens': Mensagem.objects.filter(turma=turma, autor=u, chamada=None, apagada=False).count(),
            'numeros': None,
        }
        if matricula.papel == Matricula.Papel.ALUNO and (sou_professor or eu):
            avaliaveis = Atividade.objects.filter(turma=turma, status=Atividade.Status.PUBLICADA).exclude(
                tipo=Atividade.Tipo.MATERIAL
            )
            entregas = Entrega.objects.filter(atividade__in=avaliaveis, aluno=u)
            entregas = entregas.exclude(status=Entrega.Status.EM_ANDAMENTO)
            feitas = entregas.values('atividade').distinct().count()
            notas = [float(e.nota) for e in entregas if e.nota is not None]
            dados['numeros'] = {
                'atividades': avaliaveis.count(),
                'entregues': feitas,
                'media': round(sum(notas) / len(notas), 1) if notas else None,
                'atrasadas': sum(1 for e in entregas if e.atrasada),
                'anuladas': entregas.filter(anulada=True).count(),
            }
        return Response(dados)

    @extend_schema(summary='Remover alguém da turma ou mudar o papel')
    @action(detail=True, methods=['post'], url_path=r'pessoas/(?P<usuario_id>\d+)')
    def gerenciar_pessoa(self, request, pk=None, usuario_id=None):
        turma = self.get_object()
        exigir_professor(request.user, turma)
        if int(usuario_id) == turma.dono_id:
            raise ValidationError('Não é possível alterar quem criou a turma.')
        matricula = turma.matriculas.filter(usuario_id=usuario_id).first()
        if matricula is None:
            raise ValidationError('Essa pessoa não está na turma.')
        acao = request.data.get('acao')
        if acao == 'remover':
            matricula.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        if acao in Matricula.Papel.values:
            matricula.papel = acao
            matricula.save(update_fields=['papel'])
            return Response(MatriculaSerializer(matricula).data)
        raise ValidationError({'acao': 'Use "remover", "professor" ou "aluno".'})

    @extend_schema(methods=['GET'], summary='Mural da turma', responses={200: AvisoSerializer(many=True)})
    @extend_schema(
        methods=['POST'], summary='Publicar no mural', request=AvisoSerializer, responses={201: AvisoSerializer}
    )
    @action(detail=True, methods=['get', 'post'])
    def avisos(self, request, pk=None):
        turma = self.get_object()
        if request.method == 'GET':
            avisos = turma.avisos.select_related('autor')
            return Response(AvisoSerializer(avisos, many=True).data)
        exigir_professor(request.user, turma)
        serializer = AvisoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(turma=turma, autor=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class AvisoViewSet(mixins.UpdateModelMixin, mixins.DestroyModelMixin, GenericViewSet):
    """Editar ou apagar um aviso do mural (só professores da turma)."""

    serializer_class = AvisoSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Aviso.objects.filter(
            turma__matriculas__usuario=self.request.user,
            turma__matriculas__papel=Matricula.Papel.PROFESSOR,
        )


class NotasMixin:
    """Ações de notas da turma (somadas ao TurmaViewSet)."""

    @extend_schema(summary='Notas da turma: todos os alunos (professor) ou as suas (aluno)')
    @action(detail=True, methods=['get'])
    def notas(self, request, pk=None):
        turma = self.get_object()
        if turma.eh_professor(request.user):
            return Response(notas_da_turma(turma))
        return Response(notas_da_turma(turma, aluno=request.user))

    @extend_schema(summary='Períodos da turma (bimestres, trimestres...) e como a média é calculada')
    @action(detail=True, methods=['get', 'put'])
    def periodos(self, request, pk=None):
        turma = self.get_object()
        if request.method == 'GET':
            return Response(config_turma(turma, list(turma.periodos.all())))
        exigir_professor(request.user, turma)
        dados = request.data or {}
        lista = dados.get('periodos', [])
        if not isinstance(lista, list) or len(lista) > 12:
            raise ValidationError({'periodos': 'Envie uma lista com até 12 períodos.'})
        from decimal import Decimal, InvalidOperation

        with transaction.atomic():
            for campo in ('nota_maxima', 'media_aprovacao'):
                if campo in dados:
                    try:
                        valor = Decimal(str(dados[campo]))
                    except (InvalidOperation, ValueError):
                        raise ValidationError({campo: 'Informe um número.'}) from None
                    if valor < 0:
                        raise ValidationError({campo: 'Informe um número positivo.'})
                    setattr(turma, campo, valor)
            if dados.get('calculo_notas') in Turma.Calculo.values:
                turma.calculo_notas = dados['calculo_notas']
            if turma.media_aprovacao > turma.nota_maxima:
                raise ValidationError({'media_aprovacao': 'A média para aprovar não pode passar da nota máxima.'})
            turma.save()
            try:
                periodos = salvar_periodos(turma, lista)
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationError({'periodos': 'Confira os pesos e as datas.'}) from None
        return Response(config_turma(turma, periodos))


TurmaViewSet.notas = NotasMixin.notas
TurmaViewSet.periodos = NotasMixin.periodos
