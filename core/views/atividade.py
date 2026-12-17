import random
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet, ModelViewSet

from core.exportar import bloco_para_markdown
from core.gabarito import corrigir, tem_questao_manual
from core.models import Atividade, Bloco, Entrega, Matricula
from core.notificacoes import notificar
from core.permissions import exigir_professor, turma_do_membro
from core.serializers import (
    AtividadeSerializer,
    BlocoSerializer,
    CorrecaoSerializer,
    EntregaProfessorSerializer,
    EntregaSerializer,
)


def turmas_onde(user, papel=None):
    filtro = Matricula.objects.filter(usuario=user)
    if papel:
        filtro = filtro.filter(papel=papel)
    return filtro.values('turma_id')


def atividades_visiveis(user):
    """Atividades que o usuário pode ver: tudo nas turmas em que é professor, só o publicado nas outras."""
    agora = timezone.now()
    return Atividade.objects.filter(
        Q(turma_id__in=turmas_onde(user, Matricula.Papel.PROFESSOR))
        | Q(
            turma_id__in=turmas_onde(user, Matricula.Papel.ALUNO),
            status=Atividade.Status.PUBLICADA,
        )
        & (Q(publicar_em__isnull=True) | Q(publicar_em__lte=agora))
    )


def blocos_da_entrega(entrega):
    """Blocos que valem para esta entrega: na prova com sorteio, só as questões que o aluno recebeu."""
    blocos = list(entrega.atividade.blocos.all())
    if entrega.questoes_sorteadas:
        recebidas = set(entrega.ordem_questoes or [])
        blocos = [b for b in blocos if b.tipo != 'question' or b.id in recebidas]
    return blocos


def finalizar_entrega(entrega):
    """Envia a entrega e aplica a correção automática das questões objetivas."""
    atividade = entrega.atividade
    blocos = blocos_da_entrega(entrega)
    nota, total, correcao = corrigir(blocos, entrega.respostas)
    entrega.status = Entrega.Status.ENVIADA
    entrega.enviada_em = timezone.now()
    if total:
        # Escala a nota para o valor da atividade, se ele foi definido.
        if atividade.pontos is not None:
            nota = (nota / total * atividade.pontos).quantize(Decimal('0.01'))
        entrega.nota_automatica = nota
        entrega.correcao = correcao
        if not tem_questao_manual(blocos):
            entrega.nota = nota
            entrega.status = Entrega.Status.DEVOLVIDA
    entrega.save()
    return entrega


SAIDAS_PARA_ANULAR = 2


class AtividadeViewSet(ModelViewSet):
    serializer_class = AtividadeSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = atividades_visiveis(self.request.user).select_related('turma', 'autor').prefetch_related('blocos')
        params = self.request.query_params
        for campo in ('turma', 'tipo', 'status', 'topico'):
            valor = params.get(campo)
            if valor:
                qs = qs.filter(**{campo: valor})
        return qs

    def _eh_professor(self, atividade):
        return atividade.turma.eh_professor(self.request.user)

    def _exigir_professor(self, atividade):
        exigir_professor(self.request.user, atividade.turma)

    def _contexto_aluno(self, atividade):
        """Na prova, o aluno só vê as questões depois de começar uma tentativa."""
        ctx = self.get_serializer_context()
        if atividade.tipo != Atividade.Tipo.PROVA:
            return ctx
        entrega = atividade.entregas.filter(aluno=self.request.user).order_by('-tentativa').first()
        if entrega is None:
            ctx['ocultar_blocos'] = True
            return ctx
        ctx['ordem'] = entrega.ordem_questoes
        ctx['so_ordem'] = entrega.questoes_sorteadas
        if entrega.status != Entrega.Status.EM_ANDAMENTO and atividade.resultado_visivel():
            ctx['mostrar_gabarito'] = True
        return ctx

    def retrieve(self, request, *args, **kwargs):
        atividade = self.get_object()
        if self._eh_professor(atividade):
            ctx = {**self.get_serializer_context(), 'mostrar_gabarito': True}
        else:
            ctx = self._contexto_aluno(atividade)
        return Response(AtividadeSerializer(atividade, context=ctx).data)

    def list(self, request, *args, **kwargs):
        # Na listagem, só o professor recebe os blocos completos; aluno recebe sem prova aberta.
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        itens = page if page is not None else queryset
        professor_em = set(
            Matricula.objects.filter(usuario=request.user, papel=Matricula.Papel.PROFESSOR).values_list(
                'turma_id', flat=True
            )
        )
        dados = []
        for atividade in itens:
            if atividade.turma_id in professor_em:
                ctx = {**self.get_serializer_context(), 'mostrar_gabarito': True}
            else:
                ctx = {**self.get_serializer_context(), 'ocultar_blocos': atividade.tipo == Atividade.Tipo.PROVA}
            dados.append(AtividadeSerializer(atividade, context=ctx).data)
        if page is not None:
            return self.get_paginated_response(dados)
        return Response(dados)

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if self.action in {'create', 'update', 'partial_update'}:
            ctx['mostrar_gabarito'] = True
        return ctx

    def perform_update(self, serializer):
        self._exigir_professor(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        self._exigir_professor(instance)
        instance.delete()

    def perform_create(self, serializer):
        serializer.save(autor=self.request.user)

    @extend_schema(
        methods=['GET'],
        summary='Listar blocos de uma atividade',
        responses={200: BlocoSerializer(many=True)},
    )
    @extend_schema(
        methods=['POST'],
        summary='Adicionar blocos a uma atividade',
        request=BlocoSerializer(many=True),
        responses={201: BlocoSerializer(many=True)},
    )
    @action(detail=True, methods=['get', 'post'])
    def blocos(self, request, pk=None):
        atividade = self.get_object()
        if request.method == 'GET':
            return self.retrieve(request, pk=pk)

        self._exigir_professor(atividade)
        serializer = BlocoSerializer(data=request.data, many=True)
        serializer.is_valid(raise_exception=True)
        ultima = atividade.blocos.order_by('-ordem').values_list('ordem', flat=True).first()
        inicio = -1 if ultima is None else ultima
        for offset, bloco in enumerate(serializer.validated_data):
            bloco['ordem'] = inicio + 1 + offset
            Bloco.objects.create(atividade=atividade, **bloco)
        out = BlocoSerializer(atividade.blocos.all().order_by('ordem'), many=True)
        return Response(out.data, status=status.HTTP_201_CREATED)

    @extend_schema(
        summary='Duplicar atividade',
        description='Copia a atividade como rascunho, na mesma turma ou em outra turma em que você é professor.',
        responses={201: AtividadeSerializer},
    )
    @action(detail=True, methods=['post'])
    @transaction.atomic
    def duplicar(self, request, pk=None):
        original = self.get_object()
        self._exigir_professor(original)
        destino = original.turma
        turma_id = request.data.get('turma')
        if turma_id:
            destino, _papel = turma_do_membro(request.user, turma_id)
            exigir_professor(request.user, destino)
        copia = Atividade.objects.get(pk=original.pk)
        copia.pk = None
        copia.turma = destino
        copia.autor = request.user
        copia.titulo = f'Cópia de {original.titulo}'[:200]
        copia.status = Atividade.Status.RASCUNHO
        copia.fixada = False
        copia.resultado_liberado = False
        copia.save()
        for bloco in original.blocos.all().order_by('ordem'):
            Bloco.objects.create(atividade=copia, tipo=bloco.tipo, ordem=bloco.ordem, dados=bloco.dados)
        ctx = {**self.get_serializer_context(), 'mostrar_gabarito': True}
        return Response(AtividadeSerializer(copia, context=ctx).data, status=status.HTTP_201_CREATED)

    # ---------------------------------------------------------------
    # Entregas e provas (lado do aluno)
    # ---------------------------------------------------------------

    @extend_schema(summary='Começar (ou retomar) uma entrega ou tentativa de prova', responses={200: EntregaSerializer})
    @action(detail=True, methods=['post'])
    def iniciar(self, request, pk=None):
        atividade = self.get_object()
        if self._eh_professor(atividade):
            raise PermissionDenied('Professores não respondem às atividades da própria turma.')
        if not atividade.aceita_respostas:
            raise ValidationError('Essa atividade não recebe respostas.')

        atual = atividade.entregas.filter(aluno=request.user).order_by('-tentativa').first()
        if atual and atual.status == Entrega.Status.EM_ANDAMENTO:
            if atual.expirada:
                finalizar_entrega(atual)
            else:
                return Response(EntregaSerializer(atual).data)

        if atividade.tipo == Atividade.Tipo.PROVA and atividade.prazo_encerrado:
            raise ValidationError('O prazo dessa prova já terminou.')
        feitas = atividade.entregas.filter(aluno=request.user).count()
        if feitas >= atividade.tentativas:
            raise ValidationError('Você já usou todas as tentativas.')

        ordem = []
        sorteadas = False
        questoes = list(atividade.blocos.filter(tipo='question').values_list('id', flat=True))
        if atividade.sortear and atividade.sortear < len(questoes):
            # Cada aluno recebe um conjunto diferente de questões, já em ordem aleatória.
            ordem = random.sample(questoes, atividade.sortear)
            sorteadas = True
        elif atividade.embaralhar:
            ordem = questoes
            random.shuffle(ordem)
        try:
            with transaction.atomic():
                entrega = Entrega.objects.create(
                    atividade=atividade,
                    aluno=request.user,
                    tentativa=feitas + 1,
                    ordem_questoes=ordem,
                    questoes_sorteadas=sorteadas,
                )
        except IntegrityError:
            # Dois cliques ao mesmo tempo: a outra requisição já criou a tentativa, devolve ela.
            entrega = atividade.entregas.filter(aluno=request.user, tentativa=feitas + 1).first()
            return Response(EntregaSerializer(entrega).data)
        return Response(EntregaSerializer(entrega).data, status=status.HTTP_201_CREATED)

    @extend_schema(summary='Minhas entregas nesta atividade', responses={200: EntregaSerializer(many=True)})
    @action(detail=True, methods=['get'], url_path='minhas-entregas')
    def minhas_entregas(self, request, pk=None):
        atividade = self.get_object()
        entregas = atividade.entregas.filter(aluno=request.user).order_by('-tentativa')
        for entrega in entregas:
            if entrega.status == Entrega.Status.EM_ANDAMENTO and entrega.expirada:
                finalizar_entrega(entrega)
        return Response(EntregaSerializer(entregas, many=True).data)

    # ---------------------------------------------------------------
    # Lado do professor
    # ---------------------------------------------------------------

    @extend_schema(summary='Entregas dos alunos (professor)', responses={200: EntregaProfessorSerializer(many=True)})
    @action(detail=True, methods=['get'])
    def entregas(self, request, pk=None):
        atividade = self.get_object()
        self._exigir_professor(atividade)
        entregas = atividade.entregas.select_related('aluno').order_by('aluno__name', '-tentativa')
        return Response(EntregaProfessorSerializer(entregas, many=True).data)

    @extend_schema(summary='Liberar (ou esconder) o resultado da prova para os alunos')
    @action(detail=True, methods=['post'], url_path='liberar-resultado')
    def liberar_resultado(self, request, pk=None):
        atividade = self.get_object()
        self._exigir_professor(atividade)
        atividade.resultado_liberado = bool(request.data.get('liberado', True))
        atividade.save(update_fields=['resultado_liberado', 'atualizado_em'])
        return Response({'resultado_liberado': atividade.resultado_liberado})

    @extend_schema(
        summary='Exportar atividade',
        description='Exporta a atividade em Markdown ou PDF.',
        parameters=[OpenApiParameter('formato', str)],
        responses={200: str},
    )
    @action(detail=True, methods=['get'])
    def exportar(self, request, pk=None):
        atividade = self.get_object()
        self._exigir_professor(atividade)
        formato = request.query_params.get('formato', 'markdown')

        if formato == 'pdf':
            return Response(
                {'detail': 'Exportação em PDF ainda não está disponível.'},
                status=status.HTTP_501_NOT_IMPLEMENTED,
            )

        md = [f'# {atividade.titulo}']
        if atividade.descricao:
            md.extend(['', atividade.descricao])
        md.append('')

        for bloco in atividade.blocos.all().order_by('ordem'):
            md.extend(bloco_para_markdown(bloco.tipo, bloco.dados or {}))

        return HttpResponse('\n'.join(md).strip(), content_type='text/markdown; charset=utf-8')

    @extend_schema(
        summary='Importar atividade a partir de Markdown',
        description='Converte texto Markdown em blocos e cria a atividade como rascunho na turma informada.',
        responses={201: AtividadeSerializer},
    )
    @action(detail=False, methods=['post'])
    def importar(self, request):
        turma, _papel = turma_do_membro(request.user, request.data.get('turma'))
        exigir_professor(request.user, turma)
        markdown = request.data.get('markdown', '')
        if not markdown:
            raise ValidationError({'markdown': 'Informe o conteúdo em Markdown.'})

        atividade = Atividade.objects.create(
            turma=turma,
            titulo=request.data.get('titulo') or 'Atividade importada',
            autor=request.user,
            status=Atividade.Status.RASCUNHO,
        )
        for ordem, bloco in enumerate(self._markdown_para_blocos(markdown)):
            Bloco.objects.create(atividade=atividade, ordem=ordem, **bloco)

        ctx = {**self.get_serializer_context(), 'mostrar_gabarito': True}
        return Response(AtividadeSerializer(atividade, context=ctx).data, status=status.HTTP_201_CREATED)

    @staticmethod
    def _markdown_para_blocos(markdown):
        blocos = []
        lines = markdown.splitlines()
        i = 0
        while i < len(lines):
            line = lines[i].rstrip()

            if not line.strip():
                i += 1
                continue

            if line.strip().startswith('```'):
                lang = line.strip()[3:].strip()
                codigo = []
                i += 1
                while i < len(lines) and not lines[i].strip().startswith('```'):
                    codigo.append(lines[i])
                    i += 1
                i += 1  # pula a linha do ``` final
                blocos.append({'tipo': 'code', 'dados': {'content': '\n'.join(codigo), 'language': lang}})
                continue

            if line.startswith('#'):
                level = len(line) - len(line.lstrip('#'))
                blocos.append({
                    'tipo': 'heading',
                    'dados': {'content': line.lstrip('# ').strip(), 'level': min(level, 6)},
                })
                i += 1
                continue

            if line.startswith('- ') or line.startswith('* '):
                itens = []
                while i < len(lines) and lines[i].strip().startswith(('- ', '* ')):
                    itens.append(lines[i].strip()[2:].strip())
                    i += 1
                blocos.append({'tipo': 'list', 'dados': {'items': itens, 'ordered': False}})
                continue

            if line.startswith('> '):
                blocos.append({'tipo': 'quote', 'dados': {'content': line[2:].strip(), 'author': ''}})
                i += 1
                continue

            paragrafo = [line]
            i += 1
            while i < len(lines) and lines[i].strip() and not lines[i].startswith(('#', '- ', '* ', '> ', '```')):
                paragrafo.append(lines[i].strip())
                i += 1
            blocos.append({'tipo': 'text', 'dados': {'content': ' '.join(paragrafo)}})

        return blocos


class EntregaViewSet(mixins.RetrieveModelMixin, mixins.UpdateModelMixin, mixins.ListModelMixin, GenericViewSet):
    """
    Entregas. O aluno vê e edita as próprias (enquanto estão em andamento);
    o professor vê as da turma e corrige.
    """

    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        user = self.request.user
        qs = Entrega.objects.select_related('atividade', 'atividade__turma', 'aluno').filter(
            Q(aluno=user) | Q(atividade__turma_id__in=turmas_onde(user, Matricula.Papel.PROFESSOR))
        )
        atividade = self.request.query_params.get('atividade')
        if atividade:
            qs = qs.filter(atividade_id=atividade)
        return qs

    def get_serializer_class(self):
        return EntregaSerializer

    def _eh_dono(self, entrega):
        return entrega.aluno_id == self.request.user.id

    def retrieve(self, request, *args, **kwargs):
        entrega = self.get_object()
        if self._eh_dono(entrega):
            return Response(EntregaSerializer(entrega).data)
        return Response(EntregaProfessorSerializer(entrega).data)

    def list(self, request, *args, **kwargs):
        dados = [
            (EntregaSerializer if self._eh_dono(e) else EntregaProfessorSerializer)(e).data
            for e in self.get_queryset().order_by('-iniciada_em')
        ]
        return Response(dados)

    def perform_update(self, serializer):
        entrega = serializer.instance
        if not self._eh_dono(entrega):
            raise PermissionDenied('Use a correção para alterar a entrega de um aluno.')
        if entrega.status != Entrega.Status.EM_ANDAMENTO:
            raise ValidationError('Essa entrega já foi enviada.')
        if entrega.expirada:
            finalizar_entrega(entrega)
            raise ValidationError('O tempo acabou. Suas respostas salvas foram enviadas.')
        serializer.save()

    @extend_schema(summary='Enviar a entrega ou a prova', responses={200: EntregaSerializer})
    @action(detail=True, methods=['post'])
    def enviar(self, request, pk=None):
        entrega = self.get_object()
        if not self._eh_dono(entrega):
            raise PermissionDenied('Só o aluno pode enviar a própria entrega.')
        if entrega.status != Entrega.Status.EM_ANDAMENTO:
            raise ValidationError('Essa entrega já foi enviada.')
        if not entrega.expirada:
            # Salva o que veio junto com o envio (última resposta antes de enviar).
            serializer = EntregaSerializer(entrega, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
        finalizar_entrega(entrega)
        entrega.refresh_from_db()
        return Response(EntregaSerializer(entrega).data)

    @extend_schema(summary='Registrar que o aluno saiu da tela da prova', responses={200: EntregaSerializer})
    @action(detail=True, methods=['post'])
    def sair(self, request, pk=None):
        """1ª saída: só registra (o aluno é avisado e volta). 2ª saída: a prova é anulada e a nota fica zero."""
        entrega = self.get_object()
        if not self._eh_dono(entrega):
            raise PermissionDenied('Só o aluno registra a própria saída.')
        if entrega.status != Entrega.Status.EM_ANDAMENTO:
            return Response(EntregaSerializer(entrega).data)
        entrega.saidas += 1
        if entrega.saidas >= SAIDAS_PARA_ANULAR:
            entrega.anulada = True
            entrega.status = Entrega.Status.DEVOLVIDA
            entrega.nota = Decimal('0')
            entrega.nota_automatica = Decimal('0')
            entrega.enviada_em = timezone.now()
            entrega.comentario = 'Prova anulada: o aluno saiu da tela da prova duas vezes.'
            notificar(
                [entrega.atividade.turma.dono],
                'entrega',
                f'{request.user.name or request.user.email} teve a prova anulada',
                f'Saiu da tela de "{entrega.atividade.titulo}" duas vezes. A nota ficou zero.',
                f'/turmas/{entrega.atividade.turma_id}/atividades/{entrega.atividade_id}',
                entrega.atividade.turma,
            )
        entrega.save()
        return Response(EntregaSerializer(entrega).data)

    @extend_schema(
        summary='Corrigir a entrega (professor)',
        request=CorrecaoSerializer,
        responses={200: EntregaProfessorSerializer},
    )
    @action(detail=True, methods=['post'])
    def corrigir(self, request, pk=None):
        entrega = self.get_object()
        exigir_professor(request.user, entrega.atividade.turma)
        dados = CorrecaoSerializer(data=request.data)
        dados.is_valid(raise_exception=True)
        nota = dados.validated_data.get('nota')
        teto = entrega.atividade.pontos
        if nota is not None and teto is not None and nota > teto:
            raise ValidationError({'nota': f'A nota máxima desta atividade é {teto}.'})
        if 'nota' in dados.validated_data:
            entrega.nota = dados.validated_data['nota']
        if 'comentario' in dados.validated_data:
            entrega.comentario = dados.validated_data['comentario']
        if 'correcao' in dados.validated_data:
            entrega.correcao = {**(entrega.correcao or {}), **dados.validated_data['correcao']}
        if entrega.status == Entrega.Status.EM_ANDAMENTO:
            entrega.enviada_em = entrega.enviada_em or timezone.now()
        entrega.status = Entrega.Status.DEVOLVIDA
        entrega.save()
        return Response(EntregaProfessorSerializer(entrega).data)
