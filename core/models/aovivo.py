"""Quiz ao vivo: o professor projeta as perguntas e a turma responde pelo celular, com ranking."""

from django.conf import settings
from django.db import models

from .atividade import Atividade
from .turma import Turma


class SessaoAoVivo(models.Model):
    class Estado(models.TextChoices):
        ESPERA = 'espera', 'Esperando a turma'
        PERGUNTA = 'pergunta', 'Pergunta aberta'
        RESULTADO = 'resultado', 'Mostrando a resposta'
        FIM = 'fim', 'Encerrado'

    turma = models.ForeignKey(Turma, on_delete=models.CASCADE, related_name='sessoes_ao_vivo')
    atividade = models.ForeignKey(Atividade, on_delete=models.CASCADE, related_name='sessoes_ao_vivo')
    professor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.ESPERA)
    # ids dos blocos de questão objetiva, na ordem em que serão feitos
    questoes = models.JSONField(default=list)
    indice = models.IntegerField(default=-1)
    segundos = models.PositiveSmallIntegerField(default=20)
    pergunta_iniciada_em = models.DateTimeField(null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    encerrado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-criado_em']


class RespostaAoVivo(models.Model):
    sessao = models.ForeignKey(SessaoAoVivo, on_delete=models.CASCADE, related_name='respostas')
    aluno = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    indice = models.IntegerField()
    resposta = models.JSONField(null=True)
    correta = models.BooleanField(default=False)
    pontos = models.PositiveIntegerField(default=0)
    tempo_ms = models.PositiveIntegerField(default=0)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['sessao', 'aluno', 'indice'], name='uma_resposta_por_pergunta')]
