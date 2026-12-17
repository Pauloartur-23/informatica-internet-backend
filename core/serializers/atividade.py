from django.db import transaction
from rest_framework import serializers
from rest_framework.serializers import ModelSerializer

from core.gabarito import sem_gabarito
from core.models import Atividade, Bloco, Turma


class BlocoSerializer(ModelSerializer):
    class Meta:
        model = Bloco
        fields = ['id', 'atividade', 'tipo', 'ordem', 'dados']
        read_only_fields = ['id', 'atividade']
        extra_kwargs = {'ordem': {'required': False, 'default': 0}}


class BlocoNestedSerializer(ModelSerializer):
    """Bloco dentro da atividade. Para quem não é professor, o gabarito das questões é removido."""

    # Gravável para que, ao editar, os blocos existentes mantenham o mesmo id.
    id = serializers.IntegerField(required=False)

    class Meta:
        model = Bloco
        fields = ['id', 'tipo', 'ordem', 'dados']
        extra_kwargs = {'ordem': {'required': False, 'default': 0}}

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.tipo == 'question' and not self.context.get('mostrar_gabarito'):
            data['dados'] = sem_gabarito(data['dados'])
        return data


def blocos_para(atividade, *, mostrar_gabarito, ordem=None, context=None, so_ordem=False):
    """
    Serializa os blocos na ordem certa (embaralhada para a prova de um aluno, se houver).
    Com `so_ordem`, ficam só as questões listadas em `ordem` (prova com questões sorteadas).
    """
    blocos = list(atividade.blocos.all())
    blocos.sort(key=lambda b: b.ordem)
    if so_ordem and ordem:
        recebidas = set(ordem)
        blocos = [b for b in blocos if b.tipo != 'question' or b.id in recebidas]
    if ordem:
        posicao = {bloco_id: i for i, bloco_id in enumerate(ordem)}
        questoes = [b for b in blocos if b.tipo == 'question']
        questoes.sort(key=lambda b: posicao.get(b.id, len(posicao)))
        it = iter(questoes)
        blocos = [next(it) if b.tipo == 'question' else b for b in blocos]
    ctx = {**(context or {}), 'mostrar_gabarito': mostrar_gabarito}
    return BlocoNestedSerializer(blocos, many=True, context=ctx).data


class AtividadeSerializer(ModelSerializer):
    blocos = BlocoNestedSerializer(many=True, required=False)
    turma = serializers.PrimaryKeyRelatedField(queryset=Turma.objects.all())
    turma_nome = serializers.CharField(source='turma.nome', read_only=True)
    autor_nome = serializers.CharField(source='autor.name', read_only=True)
    total_questoes = serializers.SerializerMethodField()

    class Meta:
        model = Atividade
        fields = [
            'id',
            'turma',
            'turma_nome',
            'autor',
            'autor_nome',
            'tipo',
            'formato',
            'inicio_em',
            'duracao',
            'titulo',
            'descricao',
            'capa',
            'topico',
            'dificuldade',
            'tempo_estimado',
            'tags',
            'status',
            'fixada',
            'publicar_em',
            'prazo',
            'pontos',
            'rubrica',
            'tempo_limite',
            'tentativas',
            'embaralhar',
            'sortear',
            'periodo',
            'mostrar_resultado',
            'resultado_liberado',
            'total_questoes',
            'criado_em',
            'atualizado_em',
            'blocos',
        ]
        read_only_fields = ['id', 'autor', 'resultado_liberado', 'criado_em', 'atualizado_em']

    def get_total_questoes(self, obj) -> int:
        total = sum(1 for b in obj.blocos.all() if b.tipo == 'question')
        # Com sorteio, cada aluno responde só `sortear` questões.
        return min(total, obj.sortear) if obj.sortear else total

    def validate_rubrica(self, valor):
        if not isinstance(valor, list) or len(valor) > 12:
            raise serializers.ValidationError('A rubrica aceita até 12 critérios.')
        limpa = []
        for c in valor:
            niveis = c.get('niveis') if isinstance(c, dict) else None
            if not isinstance(niveis, list) or not 1 <= len(niveis) <= 6:
                raise serializers.ValidationError('Cada critério precisa de 1 a 6 níveis.')
            try:
                niveis = [{'nome': str(n.get('nome', ''))[:80], 'pontos': float(n.get('pontos') or 0)} for n in niveis]
            except (TypeError, ValueError, AttributeError):
                raise serializers.ValidationError('Os pontos dos níveis precisam ser números.') from None
            limpa.append({'criterio': str(c.get('criterio', ''))[:120], 'niveis': niveis})
        return limpa

    def validate(self, attrs):
        attrs = self._validar_basico(attrs)
        periodo = attrs.get('periodo')
        turma = attrs.get('turma', getattr(self.instance, 'turma', None))
        if periodo and turma and periodo.turma_id != turma.id:
            raise serializers.ValidationError({'periodo': 'Esse período é de outra turma.'})
        return attrs

    def validate_turma(self, turma):
        request = self.context.get('request')
        if request and not turma.eh_professor(request.user):
            raise serializers.ValidationError('Você só pode lançar atividades nas turmas em que é professor.')
        if self.instance and turma.pk != self.instance.turma_id:
            raise serializers.ValidationError('Não é possível mover a atividade para outra turma.')
        return turma

    def _validar_basico(self, attrs):
        fixada = attrs.get('fixada', getattr(self.instance, 'fixada', False))
        status = attrs.get('status', getattr(self.instance, 'status', None))
        if fixada and status != Atividade.Status.PUBLICADA:
            raise serializers.ValidationError({'fixada': 'Apenas atividades publicadas podem ser fixadas.'})
        tentativas = attrs.get('tentativas', getattr(self.instance, 'tentativas', 1))
        if tentativas < 1:
            raise serializers.ValidationError({'tentativas': 'Permita pelo menos uma tentativa.'})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        mostrar = self.context.get('mostrar_gabarito', False)
        ocultar_blocos = self.context.get('ocultar_blocos', False)
        if ocultar_blocos:
            data['blocos'] = []
        else:
            data['blocos'] = blocos_para(
                instance,
                mostrar_gabarito=mostrar,
                ordem=self.context.get('ordem'),
                context=self.context,
                so_ordem=self.context.get('so_ordem', False),
            )
        return data

    @transaction.atomic
    def create(self, validated_data):
        blocos = validated_data.pop('blocos', [])
        atividade = Atividade.objects.create(**validated_data)
        self._set_blocos(atividade, blocos)
        return atividade

    @transaction.atomic
    def update(self, instance, validated_data):
        blocos = validated_data.pop('blocos', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if blocos is not None:
            self._set_blocos(instance, blocos)
        return instance

    @staticmethod
    def _set_blocos(atividade, blocos):
        """
        Atualiza os blocos mantendo o id dos que já existiam.

        Isso importa porque as respostas dos alunos são guardadas pelo id do bloco de questão.
        """
        existentes = {b.id: b for b in atividade.blocos.all()}
        mantidos = set()
        for ordem, recebido in enumerate(blocos):
            bloco = dict(recebido)
            bloco.pop('ordem', None)
            bloco_id = bloco.pop('id', None)
            if bloco_id in existentes:
                atual = existentes[bloco_id]
                atual.tipo = bloco.get('tipo', atual.tipo)
                atual.dados = bloco.get('dados', atual.dados)
                atual.ordem = ordem
                atual.save()
                mantidos.add(bloco_id)
            else:
                Bloco.objects.create(atividade=atividade, ordem=ordem, **bloco)
        atividade.blocos.exclude(id__in=mantidos).filter(id__in=existentes.keys()).delete()
