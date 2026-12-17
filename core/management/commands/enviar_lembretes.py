"""
Manda um e-mail para cada aluno com tarefa ou prova vencendo nas próximas horas e ainda sem entrega.
Rode de hora em hora (cron do servidor, ex.: Render Cron Job): python manage.py enviar_lembretes
"""

from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import Atividade, Entrega, LembreteEnviado, Matricula


class Command(BaseCommand):
    help = 'Envia lembretes de prazo por e-mail (uma vez por atividade e aluno).'

    def add_arguments(self, parser):
        parser.add_argument('--horas', type=int, default=24, help='Avisar prazos que vencem dentro de quantas horas.')
        parser.add_argument('--simular', action='store_true', help='Só mostra quem receberia, sem enviar.')

    def handle(self, *args, horas, simular, **kwargs):
        agora = timezone.now()
        atividades = [
            a
            for a in Atividade.objects.select_related('turma').filter(
                tipo__in=[Atividade.Tipo.TAREFA, Atividade.Tipo.PROVA],
                status=Atividade.Status.PUBLICADA,
                prazo__gt=agora,
                prazo__lte=agora + timedelta(hours=horas),
                turma__arquivada=False,
            )
            if a.visivel_para_alunos
        ]
        por_aluno = defaultdict(list)
        for atividade in atividades:
            feitos = set(
                Entrega.objects.filter(
                    atividade=atividade, status__in=[Entrega.Status.ENVIADA, Entrega.Status.DEVOLVIDA]
                ).values_list('aluno_id', flat=True)
            )
            avisados = set(LembreteEnviado.objects.filter(atividade=atividade).values_list('aluno_id', flat=True))
            matriculas = Matricula.objects.select_related('usuario').filter(
                turma=atividade.turma,
                papel=Matricula.Papel.ALUNO,
                usuario__is_active=True,
                usuario__lembretes_email=True,
            )
            for m in matriculas:
                if m.usuario_id not in feitos and m.usuario_id not in avisados:
                    por_aluno[m.usuario].append(atividade)

        site = settings.FRONTEND_URLS[0]
        enviados = 0
        for aluno, lista in por_aluno.items():
            lista.sort(key=lambda a: a.prazo)
            linhas = [
                f'• {a.titulo} ({a.turma.nome}) — até {timezone.localtime(a.prazo):%d/%m às %H:%M}\n'
                f'  {site}/turmas/{a.turma_id}/atividades/{a.id}'
                for a in lista
            ]
            assunto = (
                f'Prazo chegando: {lista[0].titulo}' if len(lista) == 1 else f'{len(lista)} prazos chegando na Sala'
            )
            corpo = (
                f'Oi, {aluno.name or "tudo bem"}!\n\nEstes prazos vencem em breve e você ainda não entregou:\n\n'
                + '\n'.join(linhas)
                + f'\n\nPara não receber estes lembretes, desligue em {site}/configuracoes.'
            )
            if simular:
                self.stdout.write(f'{aluno.email}: {assunto}')
                continue
            try:
                send_mail(assunto, corpo, settings.DEFAULT_FROM_EMAIL, [aluno.email])
            except Exception as erro:  # noqa: BLE001 — um e-mail ruim não para os outros
                self.stderr.write(f'Falha para {aluno.email}: {erro}')
                continue
            LembreteEnviado.objects.bulk_create(
                [LembreteEnviado(atividade=a, aluno=aluno) for a in lista], ignore_conflicts=True
            )
            enviados += 1
        self.stdout.write(self.style.SUCCESS(f'{enviados} e-mails de lembrete enviados.'))
