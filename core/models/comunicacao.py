"""
Conversa da turma e videochamadas feitas no próprio site.

A chamada usa WebRTC entre os navegadores. O servidor só repassa os sinais (offer, answer e ICE)
de um participante para outro; cada tela consulta os sinais novos a cada segundo.
"""

from django.conf import settings
from django.db import models
from django.utils import timezone

from uploader.helpers.storage import raw_storage


class Chamada(models.Model):
    turma = models.ForeignKey('core.Turma', on_delete=models.CASCADE, related_name='chamadas')
    atividade = models.ForeignKey(
        'core.Atividade', on_delete=models.SET_NULL, null=True, blank=True, related_name='chamadas'
    )
    titulo = models.CharField(max_length=200)
    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    iniciada_em = models.DateTimeField(default=timezone.now)
    encerrada_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-iniciada_em']

    def __str__(self):
        return self.titulo

    @property
    def ativa(self):
        return self.encerrada_em is None


class ParticipanteChamada(models.Model):
    chamada = models.ForeignKey(Chamada, on_delete=models.CASCADE, related_name='participantes')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    entrou_em = models.DateTimeField(default=timezone.now)
    visto_em = models.DateTimeField(default=timezone.now)
    saiu = models.BooleanField(default=False)
    mao_levantada = models.BooleanField(default=False)
    microfone = models.BooleanField(default=True)
    camera = models.BooleanField(default=True)
    tela = models.BooleanField(default=False)

    class Meta:
        unique_together = [('chamada', 'usuario')]


class SinalChamada(models.Model):
    chamada = models.ForeignKey(Chamada, on_delete=models.CASCADE, related_name='sinais')
    de = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    para = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    tipo = models.CharField(max_length=12)
    dados = models.JSONField(default=dict)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']


class Mensagem(models.Model):
    """Mensagem no grupo da turma, ou no chat de uma chamada quando `chamada` está preenchida."""

    turma = models.ForeignKey('core.Turma', on_delete=models.CASCADE, related_name='mensagens')
    chamada = models.ForeignKey(Chamada, on_delete=models.CASCADE, null=True, blank=True, related_name='mensagens')
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='mensagens')
    texto = models.TextField(max_length=4000, blank=True)
    responde_a = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    criado_em = models.DateTimeField(auto_now_add=True)
    apagada = models.BooleanField(default=False)
    # Anexo opcional: foto, áudio gravado no navegador ou outro arquivo
    anexo = models.FileField(upload_to='grupo/%Y/%m/', storage=raw_storage, blank=True)
    anexo_tipo = models.CharField(max_length=8, blank=True)  # imagem | audio | arquivo
    anexo_nome = models.CharField(max_length=200, blank=True)
    anexo_tamanho = models.PositiveIntegerField(default=0)
    duracao = models.FloatField(null=True, blank=True)  # segundos, para áudio
    # Reações: {"👍": [id, id], "❤️": [id]}
    reacoes = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['id']
        indexes = [models.Index(fields=['turma', 'chamada', 'id'])]


class LeituraGrupo(models.Model):
    """Até onde cada pessoa leu o grupo da turma (para o contador de não lidas)."""

    turma = models.ForeignKey('core.Turma', on_delete=models.CASCADE, related_name='+')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    ultima = models.PositiveBigIntegerField(default=0)

    class Meta:
        unique_together = [('turma', 'usuario')]
