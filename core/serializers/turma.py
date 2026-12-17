from rest_framework import serializers
from rest_framework.serializers import ModelSerializer

from core.models import Aviso, Matricula, Turma

from .user import MembroSerializer

TAMANHO_CODIGO_SEM_HIFEN = 6


class TurmaSerializer(ModelSerializer):
    dono_nome = serializers.CharField(source='dono.name', read_only=True)
    papel = serializers.SerializerMethodField()
    total_alunos = serializers.SerializerMethodField()

    class Meta:
        model = Turma
        fields = [
            'id',
            'nome',
            'descricao',
            'materia',
            'capa',
            'cor',
            'codigo',
            'aceita_novos',
            'arquivada',
            'calculo_notas',
            'nota_maxima',
            'media_aprovacao',
            'dono',
            'dono_nome',
            'papel',
            'total_alunos',
            'criado_em',
            'atualizado_em',
        ]
        read_only_fields = ['id', 'codigo', 'dono', 'criado_em', 'atualizado_em']

    def get_papel(self, obj) -> str | None:
        request = self.context.get('request')
        return obj.papel_de(request.user) if request else None

    def get_total_alunos(self, obj) -> int:
        anotado = getattr(obj, 'num_alunos', None)
        if anotado is not None:
            return anotado
        return obj.matriculas.filter(papel=Matricula.Papel.ALUNO).count()


class MatriculaSerializer(ModelSerializer):
    usuario = MembroSerializer(read_only=True)

    class Meta:
        model = Matricula
        fields = ['id', 'usuario', 'papel', 'criado_em']


class EntrarTurmaSerializer(serializers.Serializer):
    codigo = serializers.CharField(max_length=10)

    def validate_codigo(self, value):
        limpo = value.strip().upper().replace(' ', '')
        if len(limpo) == TAMANHO_CODIGO_SEM_HIFEN and '-' not in limpo:
            limpo = f'{limpo[:3]}-{limpo[3:]}'
        return limpo


class AvisoSerializer(ModelSerializer):
    autor_nome = serializers.CharField(source='autor.name', read_only=True)

    class Meta:
        model = Aviso
        fields = ['id', 'turma', 'autor', 'autor_nome', 'texto', 'fixado', 'criado_em']
        read_only_fields = ['id', 'turma', 'autor', 'criado_em']
