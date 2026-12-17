"""
Banco de questões do professor e leitura de arquivos de questões (texto, .md, .csv, PDF).
"""

from django.db import transaction
from django.db.models import Count
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import GenericViewSet, ModelViewSet

from core.importar_questoes import separar
from core.models import BancoQuestoes, Questao
from core.notas import boletim

LIMITE_ARQUIVO = 8 * 1024 * 1024


class QuestaoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Questao
        fields = ['id', 'banco', 'dados', 'tags', 'ordem', 'criado_em']
        read_only_fields = ['id', 'banco', 'criado_em']

    def validate_dados(self, value):
        if not isinstance(value, dict) or not str(value.get('enunciado') or value.get('texto') or '').strip():
            raise serializers.ValidationError('A questão precisa de um enunciado.')
        return value


class BancoSerializer(serializers.ModelSerializer):
    total = serializers.IntegerField(read_only=True, source='num_questoes', default=0)

    class Meta:
        model = BancoQuestoes
        fields = ['id', 'nome', 'descricao', 'total', 'criado_em', 'atualizado_em']
        read_only_fields = ['id', 'criado_em', 'atualizado_em']


class BancoViewSet(ModelViewSet):
    """Bancos de questões de quem está logado."""

    serializer_class = BancoSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        return BancoQuestoes.objects.filter(dono=self.request.user).annotate(num_questoes=Count('questoes'))

    def perform_create(self, serializer):
        serializer.save(dono=self.request.user)

    @extend_schema(summary='Questões do banco (GET) ou adicionar várias de uma vez (POST)')
    @action(detail=True, methods=['get', 'post'])
    def questoes(self, request, pk=None):
        banco = self.get_object()
        if request.method == 'GET':
            return Response(QuestaoSerializer(banco.questoes.all(), many=True).data)
        itens = request.data.get('questoes') if isinstance(request.data, dict) else request.data
        if not isinstance(itens, list) or not itens:
            raise ValidationError({'questoes': 'Envie uma lista de questões.'})
        if len(itens) > 500:
            raise ValidationError({'questoes': 'Envie até 500 questões por vez.'})
        dados = QuestaoSerializer(data=[{'dados': (i.get('dados') if 'dados' in i else i), 'tags': i.get('tags', [])} for i in itens], many=True)
        dados.is_valid(raise_exception=True)
        inicio = banco.questoes.count()
        with transaction.atomic():
            criadas = [
                Questao.objects.create(banco=banco, dados=d['dados'], tags=d.get('tags') or [], ordem=inicio + n)
                for n, d in enumerate(dados.validated_data)
            ]
            banco.save(update_fields=['atualizado_em'])
        return Response(QuestaoSerializer(criadas, many=True).data, status=status.HTTP_201_CREATED)

    @extend_schema(summary='Separar em questões um texto, .md, .csv ou PDF (não salva nada)')
    @action(detail=False, methods=['post'], parser_classes=[MultiPartParser, FormParser, JSONParser])
    def analisar(self, request):
        arquivo = request.FILES.get('arquivo')
        texto = request.data.get('texto', '') if not arquivo else ''
        if arquivo is None and not str(texto).strip():
            raise ValidationError({'texto': 'Cole o texto das questões ou envie um arquivo.'})
        if arquivo is not None and arquivo.size > LIMITE_ARQUIVO:
            raise ValidationError({'arquivo': 'O arquivo pode ter até 8 MB.'})
        try:
            questoes = separar(texto=str(texto), arquivo=arquivo, nome=getattr(arquivo, 'name', ''))
        except Exception:  # noqa: BLE001 - PDF corrompido ou protegido
            raise ValidationError({'arquivo': 'Não deu para ler esse arquivo. Tente colar o texto.'}) from None
        if not questoes:
            raise ValidationError({'texto': 'Não encontrei questões. Numere as questões (1, 2, 3...) e as alternativas (a, b, c...).'})
        return Response({'questoes': questoes, 'total': len(questoes)})


class QuestaoViewSet(mixins.UpdateModelMixin, mixins.DestroyModelMixin, GenericViewSet):
    serializer_class = QuestaoSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Questao.objects.filter(banco__dono=self.request.user)


class BoletimView(APIView):
    """Notas de todas as turmas em que o usuário estuda, por período, com a situação final."""

    permission_classes = [IsAuthenticated]

    @extend_schema(summary='Boletim com as notas de todas as turmas')
    def get(self, request):
        return Response(boletim(request.user))
