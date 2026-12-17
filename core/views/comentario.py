"""Comentários no mural e nas atividades (para a turma ou particular entre aluno e professor)."""

from django.db.models import Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.viewsets import GenericViewSet

from core.models import Atividade, Aviso, Comentario, Matricula
from core.serializers import ComentarioSerializer


class ComentarioViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, GenericViewSet):
    serializer_class = ComentarioSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def _visiveis(self):
        user = self.request.user
        turmas = Matricula.objects.filter(usuario=user).values('turma_id')
        professor_em = Matricula.objects.filter(usuario=user, papel=Matricula.Papel.PROFESSOR).values('turma_id')
        return Comentario.objects.select_related('autor', 'aviso__turma', 'atividade__turma').filter(
            Q(aviso__turma_id__in=turmas)
            | Q(atividade__turma_id__in=turmas, aluno__isnull=True)
            | Q(atividade__turma_id__in=turmas, aluno=user)
            | Q(atividade__turma_id__in=professor_em)
        )

    @extend_schema(
        summary='Comentários de um aviso ou de uma atividade',
        parameters=[
            OpenApiParameter('aviso', int),
            OpenApiParameter('atividade', int),
            OpenApiParameter('aluno', int, description='Conversa particular com esse aluno (professor). O aluno vê só a dele.'),
            OpenApiParameter('particular', bool),
        ],
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        qs = self._visiveis()
        if self.action != 'list':
            return qs
        p = self.request.query_params
        if p.get('aviso'):
            return qs.filter(aviso_id=p['aviso'])
        if p.get('atividade'):
            qs = qs.filter(atividade_id=p['atividade'])
            if p.get('aluno'):
                return qs.filter(aluno_id=p['aluno'])
            if p.get('particular') in ('1', 'true'):
                return qs.filter(aluno=self.request.user)
            return qs.filter(aluno__isnull=True)
        raise ValidationError('Informe o aviso ou a atividade.')

    def perform_create(self, serializer):
        user = self.request.user
        aviso: Aviso | None = serializer.validated_data.get('aviso')
        atividade: Atividade | None = serializer.validated_data.get('atividade')
        aluno = serializer.validated_data.get('aluno')
        turma = aviso.turma if aviso else atividade.turma
        if not turma.matriculas.filter(usuario=user).exists():
            raise PermissionDenied('Você não participa desta turma.')
        if atividade and not turma.eh_professor(user):
            if atividade.status != Atividade.Status.PUBLICADA:
                raise PermissionDenied('Essa atividade ainda não foi publicada.')
            if aluno and aluno.id != user.id:
                raise PermissionDenied('Você só escreve na sua própria conversa com o professor.')
        if aluno and not turma.matriculas.filter(usuario=aluno, papel=Matricula.Papel.ALUNO).exists():
            raise ValidationError({'aluno': 'Essa pessoa não é aluna da turma.'})
        serializer.save(autor=user)

    def perform_destroy(self, instance):
        if instance.autor_id != self.request.user.id and not instance.turma.eh_professor(self.request.user):
            raise PermissionDenied('Só quem escreveu ou o professor pode apagar.')
        instance.delete()
