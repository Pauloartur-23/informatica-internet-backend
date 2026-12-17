"""
Banco de questões do professor: questões guardadas para reusar e sortear nas provas.
"""

from django.conf import settings
from django.db import models


class BancoQuestoes(models.Model):
    dono = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='bancos')
    nome = models.CharField(max_length=120)
    descricao = models.TextField(blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-atualizado_em']
        verbose_name = 'Banco de questões'
        verbose_name_plural = 'Bancos de questões'

    def __str__(self):
        return self.nome


class Questao(models.Model):
    """Uma questão do banco. `dados` tem o mesmo formato do bloco de questão das atividades."""

    banco = models.ForeignKey(BancoQuestoes, on_delete=models.CASCADE, related_name='questoes')
    dados = models.JSONField(default=dict)
    tags = models.JSONField(default=list, blank=True)
    ordem = models.PositiveIntegerField(default=0)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['ordem', 'id']
        verbose_name = 'Questão'
        verbose_name_plural = 'Questões'

    def __str__(self):
        return str((self.dados or {}).get('enunciado', ''))[:60]
