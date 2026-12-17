"""
Entregas de tarefas e tentativas de prova.
"""

from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from .atividade import Atividade


class Entrega(models.Model):
    """O que um aluno respondeu ou entregou em uma atividade."""

    class Status(models.TextChoices):
        EM_ANDAMENTO = 'em_andamento', 'Em andamento'
        ENVIADA = 'enviada', 'Enviada'
        DEVOLVIDA = 'devolvida', 'Corrigida'

    atividade = models.ForeignKey(Atividade, on_delete=models.CASCADE, related_name='entregas')
    aluno = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='entregas')
    tentativa = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.EM_ANDAMENTO)

    # respostas: {"<id do bloco de questão>": valor}
    respostas = models.JSONField(default=dict, blank=True)
    texto = models.TextField(blank=True)
    links = models.JSONField(default=list, blank=True)
    ordem_questoes = models.JSONField(default=list, blank=True)
    # Quando a prova sorteia questões, ordem_questoes guarda só as que este aluno recebeu
    questoes_sorteadas = models.BooleanField(default=False)

    nota_automatica = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    nota = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    correcao = models.JSONField(default=dict, blank=True)
    comentario = models.TextField(blank=True)
    # Prova: quantas vezes o aluno saiu da tela; na segunda a prova é anulada com nota zero.
    saidas = models.PositiveSmallIntegerField(default=0)
    anulada = models.BooleanField(default=False)

    iniciada_em = models.DateTimeField(auto_now_add=True)
    enviada_em = models.DateTimeField(null=True, blank=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-iniciada_em']
        constraints = [
            models.UniqueConstraint(fields=['atividade', 'aluno', 'tentativa'], name='entrega_tentativa_unica')
        ]
        verbose_name = 'Entrega'
        verbose_name_plural = 'Entregas'

    def __str__(self):
        return f'{self.aluno} · {self.atividade} · #{self.tentativa}'

    @property
    def termina_em(self):
        """Momento em que a tentativa expira (tempo limite ou prazo, o que vier antes)."""
        fim = None
        if self.atividade.tempo_limite:
            fim = self.iniciada_em + timedelta(minutes=self.atividade.tempo_limite)
        if self.atividade.tipo == Atividade.Tipo.PROVA and self.atividade.prazo:
            fim = min(fim, self.atividade.prazo) if fim else self.atividade.prazo
        return fim

    @property
    def expirada(self):
        fim = self.termina_em
        return fim is not None and timezone.now() > fim

    @property
    def atrasada(self):
        prazo = self.atividade.prazo
        return bool(prazo and self.enviada_em and self.enviada_em > prazo)
