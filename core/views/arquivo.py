from django.db.models import Q
from django.http import FileResponse
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from core.models import Arquivo, Entrega, Matricula
from core.serializers import ArquivoSerializer


class ArquivoViewSet(
    mixins.CreateModelMixin, mixins.RetrieveModelMixin, mixins.ListModelMixin, mixins.DestroyModelMixin, GenericViewSet
):
    """
    Arquivos anexados a atividades (pelo professor) ou a entregas (pelo aluno).
    Só quem participa da turma consegue ver ou baixar.
    """

    serializer_class = ArquivoSerializer
    parser_classes = [MultiPartParser, FormParser]
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        user = self.request.user
        minhas_turmas = Matricula.objects.filter(usuario=user).values('turma_id')
        professor_em = Matricula.objects.filter(usuario=user, papel=Matricula.Papel.PROFESSOR).values('turma_id')
        qs = Arquivo.objects.filter(
            Q(enviado_por=user)
            | Q(atividade__turma_id__in=minhas_turmas)
            | Q(entrega__aluno=user)
            | Q(entrega__atividade__turma_id__in=professor_em)
            | Q(aviso__turma_id__in=minhas_turmas)
        ).distinct()
        for campo in ('atividade', 'entrega', 'aviso'):
            valor = self.request.query_params.get(campo)
            if valor:
                qs = qs.filter(**{campo: valor})
        return qs

    def perform_create(self, serializer):
        user = self.request.user
        atividade = serializer.validated_data.get('atividade')
        entrega = serializer.validated_data.get('entrega')
        aviso = serializer.validated_data.get('aviso')
        if sum(bool(x) for x in (atividade, entrega, aviso)) > 1:
            raise ValidationError('Anexe o arquivo a uma coisa só: atividade, entrega ou aviso.')
        if aviso and not aviso.turma.eh_professor(user):
            raise PermissionDenied('Só o professor pode anexar arquivos ao aviso.')
        if atividade and not atividade.turma.eh_professor(user):
            raise PermissionDenied('Só o professor pode anexar arquivos à atividade.')
        if entrega:
            if entrega.aluno_id != user.id:
                raise PermissionDenied('Você só pode anexar arquivos à sua própria entrega.')
            if entrega.status != Entrega.Status.EM_ANDAMENTO:
                raise ValidationError('Essa entrega já foi enviada.')
        serializer.save(enviado_por=user)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def perform_destroy(self, instance):
        if instance.enviado_por_id != self.request.user.id:
            raise PermissionDenied('Só quem enviou o arquivo pode apagá-lo.')
        if instance.entrega and instance.entrega.status != Entrega.Status.EM_ANDAMENTO:
            raise ValidationError('Essa entrega já foi enviada.')
        instance.delete()

    @extend_schema(summary='Baixar arquivo')
    def retrieve(self, request, *args, **kwargs):
        arquivo = self.get_object()
        return FileResponse(arquivo.arquivo, as_attachment=True, filename=arquivo.nome)
