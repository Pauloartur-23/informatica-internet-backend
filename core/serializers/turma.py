from rest_framework import serializers
from rest_framework.serializers import ModelSerializer

from core.models import Aviso, Comentario, Matricula, Turma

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
    anexos = serializers.SerializerMethodField()
    total_comentarios = serializers.SerializerMethodField()

    class Meta:
        model = Aviso
        fields = ['id', 'turma', 'autor', 'autor_nome', 'texto', 'imagem', 'fixado', 'criado_em', 'anexos', 'total_comentarios']
        read_only_fields = ['id', 'turma', 'autor', 'criado_em']

    def get_anexos(self, obj) -> list:
        from .arquivo import ArquivoSerializer

        return ArquivoSerializer(obj.arquivos.all(), many=True, context=self.context).data

    def get_total_comentarios(self, obj) -> int:
        return obj.comentarios.count()


class ComentarioSerializer(ModelSerializer):
    autor_nome = serializers.SerializerMethodField()
    autor_professor = serializers.SerializerMethodField()

    class Meta:
        model = Comentario
        fields = ['id', 'aviso', 'atividade', 'aluno', 'autor', 'autor_nome', 'autor_professor', 'texto', 'criado_em']
        read_only_fields = ['id', 'autor', 'criado_em']

    def get_autor_nome(self, obj) -> str:
        if not obj.autor_id:
            return 'Conta apagada'
        return obj.autor.name or obj.autor.email.split('@')[0]

    def get_autor_professor(self, obj) -> bool:
        return bool(obj.autor_id) and obj.turma.eh_professor(obj.autor)

    def validate_texto(self, valor):
        valor = valor.strip()
        if not valor:
            raise serializers.ValidationError('Escreva alguma coisa.')
        return valor

    def validate(self, attrs):
        if bool(attrs.get('aviso')) == bool(attrs.get('atividade')):
            raise serializers.ValidationError('Comente num aviso ou numa atividade.')
        if attrs.get('aluno') and not attrs.get('atividade'):
            raise serializers.ValidationError({'aluno': 'Conversa particular só existe em atividades.'})
        return attrs
