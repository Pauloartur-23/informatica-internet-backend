from django.db.models import Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import Matricula, Turma
from core.serializers import TurmaSerializer

from .atividade import atividades_visiveis

TAMANHO_MINIMO_BUSCA = 2


@extend_schema(
    summary='Buscar nas minhas turmas',
    description='Busca turmas e atividades (título, descrição, tags e tópico) nas turmas de que você participa.',
    parameters=[OpenApiParameter('q', str), OpenApiParameter('turma', int), OpenApiParameter('tipo', str)],
    responses={200: OpenApiTypes.OBJECT},
)
class BuscaView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        termo = request.query_params.get('q', '').strip()
        if len(termo) < TAMANHO_MINIMO_BUSCA:
            return Response({'turmas': [], 'atividades': []})

        turmas = (
            Turma.objects
            .filter(matriculas__usuario=request.user)
            .filter(Q(nome__icontains=termo) | Q(materia__icontains=termo) | Q(descricao__icontains=termo))
            .distinct()[:10]
        )

        atividades = (
            atividades_visiveis(request.user)
            .filter(
                Q(titulo__icontains=termo)
                | Q(descricao__icontains=termo)
                | Q(topico__icontains=termo)
                | Q(tags__icontains=termo)
            )
            .select_related('turma')
        )
        turma = request.query_params.get('turma')
        if turma:
            atividades = atividades.filter(turma_id=turma)
        tipo = request.query_params.get('tipo')
        if tipo:
            atividades = atividades.filter(tipo=tipo)

        professor_em = set(
            Matricula.objects.filter(usuario=request.user, papel=Matricula.Papel.PROFESSOR).values_list(
                'turma_id', flat=True
            )
        )
        return Response({
            'turmas': TurmaSerializer(turmas, many=True, context={'request': request}).data,
            'atividades': [
                {
                    'id': a.id,
                    'titulo': a.titulo,
                    'descricao': a.descricao,
                    'tipo': a.tipo,
                    'status': a.status if a.turma_id in professor_em else None,
                    'prazo': a.prazo,
                    'turma': a.turma_id,
                    'turma_nome': a.turma.nome,
                }
                for a in atividades.order_by('-criado_em')[:30]
            ],
        })
