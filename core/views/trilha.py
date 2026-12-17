"""Trilhas: sequência de atividades com progresso por aluno e certificado ao concluir."""

from django.db import transaction
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import GenericViewSet, ModelViewSet

from core.models import Atividade, Certificado, Entrega, Leitura, Matricula, Trilha, TrilhaPasso

FEITA = (Entrega.Status.ENVIADA, Entrega.Status.DEVOLVIDA)


def concluidas(aluno, atividades):
    """Ids das atividades que o aluno já concluiu: material lido ou tarefa/prova enviada."""
    ids = [a.id for a in atividades]
    lidas = set(Leitura.objects.filter(aluno=aluno, atividade_id__in=ids).values_list('atividade_id', flat=True))
    enviadas = set(
        Entrega.objects.filter(aluno=aluno, atividade_id__in=ids, status__in=FEITA).values_list(
            'atividade_id', flat=True
        )
    )
    return {a.id for a in atividades if (a.id in lidas if a.tipo == Atividade.Tipo.MATERIAL else a.id in enviadas)}


def passos_visiveis(trilha, professor):
    passos = list(trilha.passos.select_related('atividade'))
    return [p for p in passos if professor or p.atividade.visivel_para_alunos]


class TrilhaSerializer(serializers.ModelSerializer):
    atividades = serializers.ListField(child=serializers.IntegerField(), write_only=True, required=False)

    class Meta:
        model = Trilha
        fields = [
            'id',
            'turma',
            'titulo',
            'descricao',
            'capa',
            'sequencial',
            'certificado',
            'carga_horaria',
            'publicada',
            'criado_em',
            'atualizado_em',
            'atividades',
        ]
        read_only_fields = ['id', 'criado_em', 'atualizado_em']

    def validate(self, attrs):
        turma = attrs.get('turma') or getattr(self.instance, 'turma', None)
        ids = attrs.get('atividades')
        if ids is not None:
            if len(ids) != len(set(ids)):
                raise ValidationError({'atividades': 'Uma atividade aparece duas vezes.'})
            achadas = Atividade.objects.filter(id__in=ids, turma=turma).count()
            if achadas != len(ids):
                raise ValidationError({'atividades': 'Use só atividades desta turma.'})
        return attrs

    def to_representation(self, trilha):
        dados = super().to_representation(trilha)
        user = self.context['request'].user
        professor = trilha.turma.eh_professor(user)
        passos = passos_visiveis(trilha, professor)
        atividades = [p.atividade for p in passos]
        dados['papel'] = 'professor' if professor else 'aluno'
        dados['passos'] = [
            {
                'atividade': a.id,
                'titulo': a.titulo,
                'tipo': a.tipo,
                'prazo': a.prazo,
                'tempo_estimado': a.tempo_estimado,
                'status': a.status,
            }
            for a in atividades
        ]
        if professor:
            alunos = list(trilha.turma.matriculas.filter(papel=Matricula.Papel.ALUNO).select_related('usuario'))
            prontos = sum(1 for m in alunos if atividades and len(concluidas(m.usuario, atividades)) == len(atividades))
            dados['progresso_turma'] = {'alunos': len(alunos), 'concluiram': prontos}
        else:
            feitas = concluidas(user, atividades)
            liberado = True
            for passo in dados['passos']:
                passo['feito'] = passo['atividade'] in feitas
                passo['liberado'] = liberado or not trilha.sequencial
                if not passo['feito']:
                    liberado = False
            cert = Certificado.objects.filter(trilha=trilha, aluno=user).first()
            dados['progresso'] = {
                'feitos': len(feitas),
                'total': len(atividades),
                'concluida': bool(atividades) and len(feitas) == len(atividades),
                'certificado': cert.codigo if cert else None,
            }
        return dados

    @transaction.atomic
    def _salvar_passos(self, trilha, ids):
        if ids is None:
            return
        trilha.passos.all().delete()
        TrilhaPasso.objects.bulk_create(TrilhaPasso(trilha=trilha, atividade_id=i, ordem=n) for n, i in enumerate(ids))

    def create(self, validated):
        ids = validated.pop('atividades', None)
        trilha = super().create(validated)
        self._salvar_passos(trilha, ids)
        return trilha

    def update(self, instance, validated):
        ids = validated.pop('atividades', None)
        validated.pop('turma', None)
        trilha = super().update(instance, validated)
        self._salvar_passos(trilha, ids)
        return trilha


def dados_certificado(cert):
    trilha = cert.trilha
    return {
        'codigo': cert.codigo,
        'aluno': cert.aluno.name or cert.aluno.email.split('@')[0],
        'trilha': trilha.titulo,
        'descricao': trilha.descricao,
        'carga_horaria': trilha.carga_horaria,
        'turma': trilha.turma.nome,
        'professor': trilha.turma.dono.name if trilha.turma.dono and trilha.turma.dono.name else '',
        'passos': trilha.passos.count(),
        'emitido_em': cert.emitido_em,
    }


class TrilhaViewSet(ModelViewSet):
    serializer_class = TrilhaSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        user = self.request.user
        turmas = Matricula.objects.filter(usuario=user).values('turma_id')
        prof = Matricula.objects.filter(usuario=user, papel=Matricula.Papel.PROFESSOR).values('turma_id')
        qs = Trilha.objects.select_related('turma', 'turma__dono').filter(turma_id__in=turmas)
        qs = qs.filter(publicada=True) | qs.filter(turma_id__in=prof)
        turma = self.request.query_params.get('turma')
        return qs.filter(turma_id=turma).distinct() if turma else qs.distinct()

    @extend_schema(parameters=[OpenApiParameter('turma', int)])
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def _so_professor(self, turma):
        if not turma.eh_professor(self.request.user):
            raise PermissionDenied('Só o professor da turma mexe nas trilhas.')

    def perform_create(self, serializer):
        self._so_professor(serializer.validated_data['turma'])
        serializer.save()

    def perform_update(self, serializer):
        self._so_professor(serializer.instance.turma)
        serializer.save()

    def perform_destroy(self, instance):
        self._so_professor(instance.turma)
        instance.delete()

    @extend_schema(summary='Emitir (ou rever) o meu certificado desta trilha')
    @action(detail=True, methods=['get'])
    def certificado(self, request, pk=None):
        trilha = self.get_object()
        if not trilha.certificado:
            raise ValidationError('Esta trilha não dá certificado.')
        atividades = [p.atividade for p in passos_visiveis(trilha, False)]
        if not atividades or len(concluidas(request.user, atividades)) < len(atividades):
            raise ValidationError('Conclua todos os passos para receber o certificado.')
        cert, _ = Certificado.objects.get_or_create(trilha=trilha, aluno=request.user)
        return Response(dados_certificado(cert))

    @extend_schema(summary='Progresso de cada aluno (professor)')
    @action(detail=True, methods=['get'])
    def progresso(self, request, pk=None):
        trilha = self.get_object()
        self._so_professor(trilha.turma)
        atividades = [p.atividade for p in passos_visiveis(trilha, False)]
        linhas = []
        for m in trilha.turma.matriculas.filter(papel=Matricula.Papel.ALUNO).select_related('usuario'):
            feitas = concluidas(m.usuario, atividades)
            linhas.append({
                'aluno': {'id': m.usuario.id, 'nome': m.usuario.name or m.usuario.email, 'foto': m.usuario.foto},
                'feitas': sorted(feitas),
                'total': len(atividades),
            })
        return Response(linhas)


class LeituraSerializer(serializers.ModelSerializer):
    class Meta:
        model = Leitura
        fields = ['id', 'atividade', 'criado_em']
        read_only_fields = ['id', 'criado_em']


class LeituraViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, GenericViewSet):
    """Materiais que eu marquei como lidos. POST é idempotente; DELETE /leituras/desmarcar/?atividade= desfaz."""

    serializer_class = LeituraSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        qs = Leitura.objects.filter(aluno=self.request.user)
        turma = self.request.query_params.get('turma')
        return qs.filter(atividade__turma_id=turma) if turma else qs

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        atividade = ser.validated_data['atividade']
        if not atividade.turma.matriculas.filter(usuario=request.user).exists() or not atividade.visivel_para_alunos:
            raise PermissionDenied('Você não tem acesso a este material.')
        leitura, criada = Leitura.objects.get_or_create(atividade=atividade, aluno=request.user)
        return Response(
            LeituraSerializer(leitura).data, status=status.HTTP_201_CREATED if criada else status.HTTP_200_OK
        )

    @action(detail=False, methods=['delete'])
    def desmarcar(self, request):
        Leitura.objects.filter(aluno=request.user, atividade_id=request.query_params.get('atividade')).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class VerificarCertificadoView(APIView):
    """Página pública: qualquer pessoa confere se um certificado é verdadeiro pelo código."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(summary='Verificar certificado pelo código')
    def get(self, request, codigo):
        cert = Certificado.objects.select_related('trilha__turma__dono', 'aluno').filter(codigo=codigo.upper()).first()
        if not cert:
            raise NotFound('Nenhum certificado com esse código.')
        return Response(dados_certificado(cert))
