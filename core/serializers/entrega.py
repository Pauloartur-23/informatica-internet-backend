from rest_framework import serializers
from rest_framework.serializers import ModelSerializer

from core.models import Entrega

from .user import MembroSerializer

CAMPOS_RESULTADO = ('nota', 'nota_automatica', 'correcao', 'comentario')


class EntregaSerializer(ModelSerializer):
    """Entrega vista pelo próprio aluno. Nota e correção só aparecem quando o resultado é liberado."""

    termina_em = serializers.DateTimeField(read_only=True)
    atrasada = serializers.BooleanField(read_only=True)
    resultado_visivel = serializers.SerializerMethodField()

    class Meta:
        model = Entrega
        fields = [
            'id',
            'atividade',
            'tentativa',
            'status',
            'respostas',
            'texto',
            'links',
            'nota',
            'nota_automatica',
            'correcao',
            'comentario',
            'resultado_visivel',
            'iniciada_em',
            'enviada_em',
            'termina_em',
            'atrasada',
            'saidas',
            'anulada',
            'atualizado_em',
        ]
        read_only_fields = [
            'id',
            'atividade',
            'tentativa',
            'status',
            'saidas',
            'anulada',
            'nota',
            'nota_automatica',
            'correcao',
            'comentario',
            'iniciada_em',
            'enviada_em',
            'atualizado_em',
        ]

    def get_resultado_visivel(self, obj) -> bool:
        if obj.status == Entrega.Status.EM_ANDAMENTO:
            return False
        if obj.atividade.resultado_visivel():
            return True
        # Tarefa comum: a nota aparece assim que o professor devolve a correção.
        return obj.status == Entrega.Status.DEVOLVIDA and obj.atividade.tipo != obj.atividade.Tipo.PROVA

    def validate_respostas(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError('Envie as respostas como um objeto {id_da_questao: resposta}.')
        return value

    def validate_links(self, value):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise serializers.ValidationError('Envie uma lista de links.')
        return value[:20]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not data['resultado_visivel']:
            for campo in CAMPOS_RESULTADO:
                data[campo] = None
        return data


class EntregaProfessorSerializer(ModelSerializer):
    """Entrega vista pelo professor da turma, com tudo."""

    aluno = MembroSerializer(read_only=True)
    termina_em = serializers.DateTimeField(read_only=True)
    atrasada = serializers.BooleanField(read_only=True)

    class Meta:
        model = Entrega
        fields = [
            'id',
            'atividade',
            'aluno',
            'tentativa',
            'status',
            'respostas',
            'texto',
            'links',
            'nota',
            'nota_automatica',
            'correcao',
            'comentario',
            'iniciada_em',
            'enviada_em',
            'termina_em',
            'atrasada',
            'saidas',
            'anulada',
            'atualizado_em',
        ]
        read_only_fields = fields


class CorrecaoSerializer(serializers.Serializer):
    nota = serializers.DecimalField(max_digits=6, decimal_places=2, required=False, allow_null=True, min_value=0)
    comentario = serializers.CharField(required=False, allow_blank=True)
    correcao = serializers.DictField(required=False)
