"""Trilhas (sequência de atividades), leitura de materiais e certificados."""

import secrets

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from .atividade import Atividade
from .turma import Turma


def gerar_codigo_certificado():
    return secrets.token_hex(6).upper()


class Trilha(models.Model):
    """Uma sequência de atividades da turma, como um cursinho: o aluno segue passo a passo."""

    turma = models.ForeignKey(Turma, on_delete=models.CASCADE, related_name='trilhas')
    titulo = models.CharField(max_length=160, verbose_name=_('Título'))
    descricao = models.TextField(blank=True, verbose_name=_('Descrição'))
    capa = models.URLField(blank=True, max_length=500)
    sequencial = models.BooleanField(default=True, verbose_name=_('Liberar um passo por vez'))
    certificado = models.BooleanField(default=True, verbose_name=_('Dá certificado ao concluir'))
    carga_horaria = models.CharField(max_length=40, blank=True, verbose_name=_('Carga horária'))
    publicada = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['criado_em']
        verbose_name = 'Trilha'
        verbose_name_plural = 'Trilhas'

    def __str__(self):
        return self.titulo


class TrilhaPasso(models.Model):
    trilha = models.ForeignKey(Trilha, on_delete=models.CASCADE, related_name='passos')
    atividade = models.ForeignKey(Atividade, on_delete=models.CASCADE, related_name='passos_trilha')
    ordem = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['ordem', 'id']
        constraints = [models.UniqueConstraint(fields=['trilha', 'atividade'], name='passo_unico_na_trilha')]


class Leitura(models.Model):
    """O aluno marcou um material como lido (conta como passo concluído na trilha)."""

    atividade = models.ForeignKey(Atividade, on_delete=models.CASCADE, related_name='leituras')
    aluno = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='leituras')
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['atividade', 'aluno'], name='leitura_unica')]


class Certificado(models.Model):
    trilha = models.ForeignKey(Trilha, on_delete=models.CASCADE, related_name='certificados')
    aluno = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='certificados')
    codigo = models.CharField(max_length=16, unique=True, default=gerar_codigo_certificado)
    emitido_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['trilha', 'aluno'], name='certificado_unico')]


class LembreteEnviado(models.Model):
    """Guarda que o lembrete de prazo já foi mandado, para não mandar duas vezes."""

    atividade = models.ForeignKey(Atividade, on_delete=models.CASCADE, related_name='lembretes')
    aluno = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='lembretes')
    enviado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['atividade', 'aluno'], name='lembrete_unico')]
