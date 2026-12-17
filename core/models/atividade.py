"""
Atividades de uma turma.
"""

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .turma import Turma


class Atividade(models.Model):
    """Qualquer coisa que o professor lança na turma: material, tarefa ou prova."""

    class Tipo(models.TextChoices):
        MATERIAL = 'material', 'Material'
        TAREFA = 'tarefa', 'Tarefa'
        PROVA = 'prova', 'Prova'

    class Formato(models.TextChoices):
        PADRAO = 'padrao', 'Padrão'
        VIDEOAULA = 'videoaula', 'Videoaula'
        AULA_AO_VIVO = 'aula_ao_vivo', 'Aula ao vivo (videochamada)'
        PROVA_AO_VIVO = 'prova_ao_vivo', 'Prova ao vivo (projetada)'

    class Status(models.TextChoices):
        RASCUNHO = 'rascunho', 'Rascunho'
        PUBLICADA = 'publicada', 'Publicada'
        ARQUIVADA = 'arquivada', 'Arquivada'

    class Resultado(models.TextChoices):
        IMEDIATO = 'imediato', 'Logo após enviar'
        APOS_PRAZO = 'apos_prazo', 'Depois do prazo'
        MANUAL = 'manual', 'Quando o professor liberar'

    turma = models.ForeignKey(Turma, on_delete=models.CASCADE, related_name='atividades')
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='atividades',
        verbose_name=_('Autor'),
    )
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.MATERIAL)
    formato = models.CharField(max_length=16, choices=Formato.choices, default=Formato.PADRAO)
    # Aula ao vivo: quando a chamada começa e quanto tempo deve durar
    inicio_em = models.DateTimeField(null=True, blank=True, verbose_name=_('Começa em'))
    duracao = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name=_('Duração (minutos)'))
    titulo = models.CharField(max_length=200, verbose_name=_('Título'))
    descricao = models.TextField(blank=True, verbose_name=_('Descrição'))
    capa = models.URLField(blank=True, max_length=500, verbose_name=_('Imagem de capa'))
    topico = models.CharField(max_length=120, blank=True, verbose_name=_('Tópico'))
    dificuldade = models.CharField(max_length=10, blank=True)
    tempo_estimado = models.CharField(max_length=40, blank=True, verbose_name=_('Tempo estimado'))
    tags = models.JSONField(default=list, blank=True)

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RASCUNHO)
    fixada = models.BooleanField(default=False, verbose_name=_('Fixar no topo'))
    publicar_em = models.DateTimeField(null=True, blank=True, verbose_name=_('Programar publicação'))
    prazo = models.DateTimeField(null=True, blank=True, verbose_name=_('Prazo de entrega'))
    pontos = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True, verbose_name=_('Valor'))
    rubrica = models.JSONField(default=list, blank=True, verbose_name=_('Rubrica'))

    # Configurações de prova
    tempo_limite = models.PositiveIntegerField(null=True, blank=True, verbose_name=_('Tempo limite (minutos)'))
    tentativas = models.PositiveSmallIntegerField(default=1, verbose_name=_('Tentativas permitidas'))
    embaralhar = models.BooleanField(default=False, verbose_name=_('Embaralhar questões'))
    mostrar_resultado = models.CharField(
        max_length=12, choices=Resultado.choices, default=Resultado.APOS_PRAZO, verbose_name=_('Mostrar resultado')
    )
    resultado_liberado = models.BooleanField(default=False)
    # Quantas questões cada aluno recebe, sorteadas entre as da prova (vazio = todas)
    sortear = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name=_('Questões sorteadas por aluno'))
    periodo = models.ForeignKey(
        'core.Periodo', on_delete=models.SET_NULL, null=True, blank=True, related_name='atividades', verbose_name=_('Período')
    )

    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-fixada', '-criado_em']
        verbose_name = 'Atividade'
        verbose_name_plural = 'Atividades'

    def __str__(self):
        return self.titulo

    @property
    def visivel_para_alunos(self):
        if self.status != self.Status.PUBLICADA:
            return False
        return self.publicar_em is None or self.publicar_em <= timezone.now()

    @property
    def aceita_respostas(self):
        return self.tipo in {self.Tipo.TAREFA, self.Tipo.PROVA}

    @property
    def prazo_encerrado(self):
        return self.prazo is not None and self.prazo <= timezone.now()

    def resultado_visivel(self):
        """Se o aluno já pode ver nota, gabarito e correção."""
        if self.resultado_liberado:
            return True
        if self.mostrar_resultado == self.Resultado.IMEDIATO:
            return True
        if self.mostrar_resultado == self.Resultado.APOS_PRAZO:
            return self.prazo_encerrado
        return False
