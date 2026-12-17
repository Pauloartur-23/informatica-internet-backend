"""Notificações de cada pessoa (sino da Sala) e inscrições de push do navegador."""

from django.conf import settings
from django.db import models
from django.utils import timezone


class Notificacao(models.Model):
    class Tipo(models.TextChoices):
        ATIVIDADE = 'atividade', 'Atividade nova'
        AVISO = 'aviso', 'Aviso no mural'
        COMENTARIO = 'comentario', 'Comentário'
        CORRECAO = 'correcao', 'Correção devolvida'
        ENTREGA = 'entrega', 'Entrega de aluno'
        MEMBRO = 'membro', 'Alguém entrou na turma'
        AO_VIVO = 'aovivo', 'Quiz ou aula ao vivo'
        MENSAGEM = 'mensagem', 'Mensagem no grupo'
        CONVITE = 'convite', 'Convite para turma'

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notificacoes')
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    titulo = models.CharField(max_length=200)
    texto = models.CharField(max_length=300, blank=True)
    link = models.CharField(max_length=300, blank=True)
    turma = models.ForeignKey('core.Turma', on_delete=models.CASCADE, null=True, blank=True)
    lida = models.BooleanField(default=False)
    # Atividade programada só aparece quando for publicada de fato.
    mostrar_em = models.DateTimeField(default=timezone.now, db_index=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-mostrar_em', '-id']


class InscricaoPush(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='inscricoes_push')
    endpoint = models.URLField(max_length=800, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    criado_em = models.DateTimeField(auto_now_add=True)
