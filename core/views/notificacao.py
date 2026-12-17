"""Sino da Sala, inscrição de push do navegador e o calendário para assinar no Google Agenda."""

import secrets
from datetime import timedelta
from datetime import timezone as dt_timezone

from django.conf import settings
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import GenericViewSet

from core.models import Atividade, InscricaoPush, Matricula, Notificacao, User


class NotificacaoSerializer(serializers.ModelSerializer):
    turma_nome = serializers.CharField(source='turma.nome', default='', read_only=True)

    class Meta:
        model = Notificacao
        fields = ['id', 'tipo', 'titulo', 'texto', 'link', 'turma', 'turma_nome', 'lida', 'mostrar_em']


class NotificacaoViewSet(GenericViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificacaoSerializer

    def get_queryset(self):
        return Notificacao.objects.select_related('turma').filter(
            usuario=self.request.user, mostrar_em__lte=timezone.now()
        )

    @extend_schema(summary='Minhas notificações (as 60 mais recentes) e quantas não li')
    def list(self, request):
        qs = self.get_queryset()
        return Response({
            'nao_lidas': qs.filter(lida=False).count(),
            'itens': NotificacaoSerializer(qs[:60], many=True).data,
        })

    @action(detail=True, methods=['post'])
    def lida(self, request, pk=None):
        self.get_queryset().filter(pk=pk).update(lida=True)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['post'], url_path='ler-todas')
    def ler_todas(self, request):
        self.get_queryset().filter(lida=False).update(lida=True)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(summary='Chave pública para o navegador assinar o push')
    @action(detail=False, methods=['get'], url_path='push-chave')
    def push_chave(self, request):
        return Response({'chave': settings.VAPID_PUBLIC_KEY})

    @extend_schema(summary='Guardar (POST) ou remover (DELETE) a inscrição de push deste navegador')
    @action(detail=False, methods=['post', 'delete'], url_path='push')
    def push(self, request):
        endpoint = str(request.data.get('endpoint', ''))[:800]
        if request.method == 'DELETE':
            InscricaoPush.objects.filter(usuario=request.user, endpoint=endpoint).delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        chaves = request.data.get('keys') or {}
        if not endpoint.startswith('https://') or not chaves.get('p256dh') or not chaves.get('auth'):
            return Response({'detail': 'Inscrição inválida.'}, status=status.HTTP_400_BAD_REQUEST)
        InscricaoPush.objects.update_or_create(
            endpoint=endpoint, defaults={'usuario': request.user, 'p256dh': chaves['p256dh'], 'auth': chaves['auth']}
        )
        return Response(status=status.HTTP_201_CREATED)

    @extend_schema(summary='Endereço do meu calendário (.ics). novo=1 troca o endereço e invalida o antigo')
    @action(detail=False, methods=['post'], url_path='agenda')
    def agenda(self, request):
        user = request.user
        if not user.token_agenda or request.data.get('novo'):
            user.token_agenda = secrets.token_urlsafe(24)
            user.save(update_fields=['token_agenda'])
        return Response({'url': f'{settings.BACKEND_URL}/api/agenda/{user.token_agenda}.ics'})


def _esc(t):
    return str(t or '').replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def _data(d):
    return d.astimezone(dt_timezone.utc).strftime('%Y%m%dT%H%M%SZ')


class AgendaIcsView(APIView):
    """Calendário em formato iCalendar: prazos de tarefas e provas das turmas da pessoa."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(exclude=True)
    def get(self, request, token):
        user = User.objects.filter(token_agenda=token, is_active=True).first() if len(token) > 10 else None
        if not user:
            return HttpResponse('Calendário não encontrado.', status=404, content_type='text/plain; charset=utf-8')
        turmas = Matricula.objects.filter(usuario=user).values('turma_id')
        prof = set(Matricula.objects.filter(usuario=user, papel='professor').values_list('turma_id', flat=True))
        atividades = (
            Atividade.objects
            .select_related('turma')
            .filter(turma_id__in=turmas, turma__arquivada=False)
            .filter(
                Q(prazo__gte=timezone.now() - timedelta(days=60), tipo__in=['tarefa', 'prova'])
                | Q(inicio_em__gte=timezone.now() - timedelta(days=60))
            )
        )
        site = settings.FRONTEND_URLS[0]
        agora = _data(timezone.now())
        linhas = [
            'BEGIN:VCALENDAR',
            'VERSION:2.0',
            'PRODID:-//Sala//Agenda//PT-BR',
            'CALSCALE:GREGORIAN',
            'METHOD:PUBLISH',
            'X-WR-CALNAME:Sala · prazos',
            'X-WR-TIMEZONE:America/Sao_Paulo',
            'REFRESH-INTERVAL;VALUE=DURATION:PT1H',
            'X-PUBLISHED-TTL:PT1H',
        ]
        for a in atividades:
            if a.turma_id not in prof and not a.visivel_para_alunos:
                continue
            link = f'{site}/turmas/{a.turma_id}/atividades/{a.id}'
            if a.inicio_em:
                inicio, fim = a.inicio_em, a.inicio_em + timedelta(minutes=a.duracao or 50)
                tipo, texto = 'Aula ao vivo', 'Videochamada na Sala.'
            else:
                inicio, fim = a.prazo - timedelta(minutes=30), a.prazo
                tipo = 'Prova' if a.tipo == Atividade.Tipo.PROVA else 'Tarefa'
                texto = 'Prazo de entrega na Sala.'
            linhas += [
                'BEGIN:VEVENT',
                f'UID:atividade-{a.id}@sala',
                f'DTSTAMP:{agora}',
                f'DTSTART:{_data(inicio)}',
                f'DTEND:{_data(fim)}',
                f'SUMMARY:{_esc(f"{tipo}: {a.titulo} ({a.turma.nome})")}',
                f'DESCRIPTION:{_esc(texto + chr(10) + link)}',
                f'URL:{link}',
                'BEGIN:VALARM',
                'ACTION:DISPLAY',
                f'DESCRIPTION:{_esc(a.titulo)}',
                'TRIGGER:-PT24H',
                'END:VALARM',
                'BEGIN:VALARM',
                'ACTION:DISPLAY',
                f'DESCRIPTION:{_esc(a.titulo)}',
                'TRIGGER:-PT1H',
                'END:VALARM',
                'END:VEVENT',
            ]
        linhas.append('END:VCALENDAR')
        corpo = '\r\n'.join(linhas) + '\r\n'
        resp = HttpResponse(corpo, content_type='text/calendar; charset=utf-8')
        resp['Content-Disposition'] = 'inline; filename="sala.ics"'
        return resp
