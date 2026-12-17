"""
Turmas (salas de aula) e matrículas.
"""

import secrets

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

# Sem caracteres ambíguos (0/O, 1/I/L) para facilitar ditar o código em sala.
ALFABETO_CODIGO = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'


def gerar_codigo():
    """Gera um código no formato ABC-123 que ainda não está em uso."""
    while True:
        bruto = ''.join(secrets.choice(ALFABETO_CODIGO) for _ in range(6))
        codigo = f'{bruto[:3]}-{bruto[3:]}'
        if not Turma.objects.filter(codigo=codigo).exists():
            return codigo


class Turma(models.Model):
    """Sala de aula criada por um usuário, que passa a ser o professor dela."""

    nome = models.CharField(max_length=120, verbose_name=_('Nome da turma'))
    descricao = models.TextField(blank=True, verbose_name=_('Descrição'))
    materia = models.CharField(max_length=120, blank=True, verbose_name=_('Matéria'))
    capa = models.URLField(blank=True, max_length=500, verbose_name=_('Imagem de capa'))
    cor = models.CharField(max_length=20, blank=True, verbose_name=_('Cor de destaque'))
    codigo = models.CharField(max_length=7, unique=True, editable=False, verbose_name=_('Código de entrada'))
    aceita_novos = models.BooleanField(default=True, verbose_name=_('Aceita novos alunos pelo código'))
    arquivada = models.BooleanField(default=False)

    # Notas: como a média é calculada e quanto o aluno precisa para passar
    class Calculo(models.TextChoices):
        MEDIA_PONDERADA = 'media_ponderada', 'Média ponderada pelos pesos dos períodos'
        MEDIA_SIMPLES = 'media_simples', 'Média simples dos períodos'
        SOMA = 'soma', 'Soma das notas dos períodos'

    calculo_notas = models.CharField(max_length=16, choices=Calculo.choices, default=Calculo.MEDIA_PONDERADA)
    nota_maxima = models.DecimalField(max_digits=6, decimal_places=2, default=10, verbose_name=_('Nota máxima'))
    media_aprovacao = models.DecimalField(max_digits=6, decimal_places=2, default=6, verbose_name=_('Média para aprovar'))
    dono = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='turmas_criadas',
        verbose_name=_('Criada por'),
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-criado_em']
        verbose_name = 'Turma'
        verbose_name_plural = 'Turmas'

    def __str__(self):
        return f'{self.nome} ({self.codigo})'

    def save(self, *args, **kwargs):
        if not self.codigo:
            self.codigo = gerar_codigo()
        super().save(*args, **kwargs)

    def papel_de(self, user):
        """Retorna 'professor', 'aluno' ou None para o usuário informado."""
        if not user or not user.is_authenticated:
            return None
        matricula = self.matriculas.filter(usuario=user).only('papel').first()
        return matricula.papel if matricula else None

    def eh_professor(self, user):
        return self.papel_de(user) == Matricula.Papel.PROFESSOR


class Matricula(models.Model):
    """Vínculo de um usuário com uma turma."""

    class Papel(models.TextChoices):
        PROFESSOR = 'professor', 'Professor'
        ALUNO = 'aluno', 'Aluno'

    turma = models.ForeignKey(Turma, on_delete=models.CASCADE, related_name='matriculas')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='matriculas')
    papel = models.CharField(max_length=10, choices=Papel.choices, default=Papel.ALUNO)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['papel', 'criado_em']
        constraints = [models.UniqueConstraint(fields=['turma', 'usuario'], name='matricula_unica')]
        verbose_name = 'Matrícula'
        verbose_name_plural = 'Matrículas'

    def __str__(self):
        return f'{self.usuario} · {self.turma} · {self.get_papel_display()}'


class Aviso(models.Model):
    """Publicação no mural da turma."""

    turma = models.ForeignKey(Turma, on_delete=models.CASCADE, related_name='avisos')
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='avisos')
    texto = models.TextField(verbose_name=_('Texto'))
    imagem = models.URLField(max_length=600, blank=True, verbose_name=_('Imagem'))
    fixado = models.BooleanField(default=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fixado', '-criado_em']
        verbose_name = 'Aviso'
        verbose_name_plural = 'Avisos'

    def __str__(self):
        return self.texto[:60]


class Periodo(models.Model):
    """Divisão do ano da turma (bimestre, trimestre, semestre...), com peso na média final."""

    turma = models.ForeignKey(Turma, on_delete=models.CASCADE, related_name='periodos')
    nome = models.CharField(max_length=60)
    ordem = models.PositiveSmallIntegerField(default=0)
    inicio = models.DateField(null=True, blank=True)
    fim = models.DateField(null=True, blank=True)
    peso = models.DecimalField(max_digits=6, decimal_places=2, default=1)

    class Meta:
        ordering = ['ordem', 'id']
        verbose_name = 'Período'
        verbose_name_plural = 'Períodos'

    def __str__(self):
        return f'{self.turma.nome} · {self.nome}'


class Comentario(models.Model):
    """
    Comentário num aviso do mural ou numa atividade.
    Na atividade, `aluno` vazio é comentário para a turma; preenchido é conversa particular entre o aluno e os professores.
    """

    aviso = models.ForeignKey(Aviso, on_delete=models.CASCADE, null=True, blank=True, related_name='comentarios')
    atividade = models.ForeignKey('core.Atividade', on_delete=models.CASCADE, null=True, blank=True, related_name='comentarios')
    aluno = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name='conversas_particulares'
    )
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='comentarios')
    texto = models.TextField(max_length=3000)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['criado_em']
        verbose_name = 'Comentário'
        verbose_name_plural = 'Comentários'

    def __str__(self):
        return self.texto[:60]

    @property
    def turma(self):
        return self.aviso.turma if self.aviso_id else self.atividade.turma
