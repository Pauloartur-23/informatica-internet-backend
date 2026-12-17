"""
Cria as notificações (sino) a partir do que acontece nas turmas e manda push para o navegador.
Os sinais ficam aqui; o apps.py importa este módulo.
"""

import json
import logging
import threading

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.utils import timezone

from core.models import (
    Atividade,
    Aviso,
    Comentario,
    Entrega,
    InscricaoPush,
    Matricula,
    Notificacao,
    SessaoAoVivo,
)

try:
    from pywebpush import WebPushException, webpush
except ImportError:  # sem a biblioteca, as notificações ficam só no sino
    webpush = None
    WebPushException = Exception

logger = logging.getLogger(__name__)
FORMATO_ATIVIDADE = {
    'videoaula': 'Videoaula nova',
    'aula_ao_vivo': 'Aula ao vivo marcada',
    'prova_ao_vivo': 'Prova ao vivo',
}
TIPO_ATIVIDADE = {'material': 'Material novo', 'tarefa': 'Tarefa nova', 'prova': 'Prova nova'}


def _quer(usuario, tipo):
    return (usuario.notificacoes_off or {}).get(tipo) is not False


def notificar(usuarios, tipo, titulo, texto='', link='', turma=None, *, mostrar_em=None, excluir=None):  # noqa: PLR0913, PLR0917
    """Cria uma notificação para cada pessoa que não desligou esse tipo, e manda push depois do commit."""
    criadas = []
    for u in usuarios:
        if u is None or (excluir and u.pk == excluir.pk) or not _quer(u, tipo):
            continue
        criadas.append(
            Notificacao(
                usuario=u,
                tipo=tipo,
                titulo=titulo[:200],
                texto=texto[:300],
                link=link,
                turma=turma,
                mostrar_em=mostrar_em or timezone.now(),
            )
        )
    if not criadas:
        return []
    Notificacao.objects.bulk_create(criadas)
    if (mostrar_em is None or mostrar_em <= timezone.now()) and settings.VAPID_PRIVATE_KEY:
        ids = [n.usuario_id for n in criadas]
        transaction.on_commit(lambda: _push_em_segundo_plano(ids, titulo, texto, link))
    return criadas


def _push_em_segundo_plano(ids, titulo, texto, link):
    threading.Thread(target=enviar_push, args=(ids, titulo, texto, link), daemon=True).start()


def enviar_push(ids, titulo, texto, link):
    if webpush is None:
        return
    dados = json.dumps({'titulo': titulo, 'texto': texto, 'url': link or '/turmas'})
    for insc in InscricaoPush.objects.filter(usuario_id__in=ids):
        try:
            webpush(
                subscription_info={'endpoint': insc.endpoint, 'keys': {'p256dh': insc.p256dh, 'auth': insc.auth}},
                data=dados,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={'sub': settings.VAPID_CONTATO},
                ttl=60 * 60 * 24,
            )
        except WebPushException as erro:
            # 404/410: o navegador cancelou a inscrição
            if getattr(erro, 'response', None) is not None and erro.response.status_code in {404, 410}:
                insc.delete()
            else:
                logger.warning('Push falhou: %s', erro)
        except Exception:  # noqa: BLE001
            logger.exception('Push falhou')


def _alunos(turma):
    return [m.usuario for m in turma.matriculas.filter(papel=Matricula.Papel.ALUNO).select_related('usuario')]


def _professores(turma):
    return [m.usuario for m in turma.matriculas.filter(papel=Matricula.Papel.PROFESSOR).select_related('usuario')]


def _membros(turma):
    return [m.usuario for m in turma.matriculas.select_related('usuario')]


# Atividade: avisa os alunos quando passa a ser publicada (ou na hora programada).
@receiver(pre_save, sender=Atividade)
def _guardar_status(sender, instance, **kwargs):
    instance._status_antes = (
        Atividade.objects.filter(pk=instance.pk).values_list('status', flat=True).first() if instance.pk else None
    )


@receiver(post_save, sender=Atividade)
def _atividade(sender, instance, created, **kwargs):
    if instance.status != Atividade.Status.PUBLICADA or getattr(instance, '_status_antes', None) == instance.status:
        return
    a = instance
    prazo = f' · até {timezone.localtime(a.prazo):%d/%m %H:%M}' if a.prazo else ''
    notificar(
        _alunos(a.turma),
        Notificacao.Tipo.ATIVIDADE,
        f'{FORMATO_ATIVIDADE.get(a.formato) or TIPO_ATIVIDADE.get(a.tipo, "Atividade nova")}: {a.titulo}',
        f'{a.turma.nome}{prazo}',
        f'/turmas/{a.turma_id}/atividades/{a.id}',
        a.turma,
        mostrar_em=a.publicar_em if a.publicar_em and a.publicar_em > timezone.now() else None,
    )


@receiver(post_save, sender=Aviso)
def _aviso(sender, instance, created, **kwargs):
    if created:
        notificar(
            _membros(instance.turma),
            Notificacao.Tipo.AVISO,
            f'Aviso em {instance.turma.nome}',
            instance.texto[:140],
            f'/turmas/{instance.turma_id}',
            instance.turma,
            excluir=instance.autor,
        )


@receiver(post_save, sender=Comentario)
def _comentario(sender, instance, created, **kwargs):
    if not created:
        return
    c = instance
    nome = c.autor.name or c.autor.email.split('@')[0] if c.autor else 'Alguém'
    turma = c.turma
    if c.aviso_id:
        alvo, link = [c.aviso.autor], f'/turmas/{turma.id}'
    elif c.aluno_id:
        alvo = [c.aluno] + _professores(turma)
        link = f'/turmas/{turma.id}/atividades/{c.atividade_id}'
    else:
        alvo, link = [c.atividade.autor], f'/turmas/{turma.id}/atividades/{c.atividade_id}'
    notificar(alvo, Notificacao.Tipo.COMENTARIO, f'{nome} comentou', c.texto[:140], link, turma, excluir=c.autor)


@receiver(pre_save, sender=Entrega)
def _guardar_entrega(sender, instance, **kwargs):
    instance._status_antes = (
        Entrega.objects.filter(pk=instance.pk).values_list('status', flat=True).first() if instance.pk else None
    )


@receiver(post_save, sender=Entrega)
def _entrega(sender, instance, **kwargs):
    antes = getattr(instance, '_status_antes', None)
    if antes == instance.status:
        return
    a = instance.atividade
    link = f'/turmas/{a.turma_id}/atividades/{a.id}'
    if instance.status == Entrega.Status.DEVOLVIDA:
        notificar(
            [instance.aluno],
            Notificacao.Tipo.CORRECAO,
            f'Correção de "{a.titulo}"',
            'O professor devolveu sua entrega.',
            link,
            a.turma,
        )
    elif instance.status == Entrega.Status.ENVIADA:
        nome = instance.aluno.name or instance.aluno.email.split('@')[0]
        notificar(
            _professores(a.turma),
            Notificacao.Tipo.ENTREGA,
            f'{nome} entregou "{a.titulo}"',
            a.turma.nome,
            link,
            a.turma,
        )


@receiver(post_save, sender=Matricula)
def _matricula(sender, instance, created, **kwargs):
    if created and instance.papel == Matricula.Papel.ALUNO:
        nome = instance.usuario.name or instance.usuario.email.split('@')[0]
        notificar(
            _professores(instance.turma),
            Notificacao.Tipo.MEMBRO,
            f'{nome} entrou em {instance.turma.nome}',
            '',
            f'/turmas/{instance.turma_id}/pessoas',
            instance.turma,
        )


@receiver(post_save, sender=SessaoAoVivo)
def _ao_vivo(sender, instance, created, **kwargs):
    if created:
        notificar(
            _alunos(instance.turma),
            Notificacao.Tipo.AO_VIVO,
            f'Quiz ao vivo agora: {instance.atividade.titulo}',
            instance.turma.nome,
            f'/aovivo/{instance.id}',
            instance.turma,
        )
