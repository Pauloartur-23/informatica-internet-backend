"""
Grupo de mensagens da turma, convites por e-mail e videochamadas no próprio site.

Tudo funciona por consulta periódica (sem websockets): a tela pede o que é novo depois do último id que já tem.
Na chamada, uma única ida ao servidor por segundo leva o estado da pessoa e os sinais WebRTC que ela quer
mandar, e traz de volta quem está na sala, os sinais endereçados a ela e as mensagens novas do chat.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from core.models import (
    Atividade,
    Chamada,
    LeituraGrupo,
    Matricula,
    Mensagem,
    Notificacao,
    ParticipanteChamada,
    SinalChamada,
)
from core.notificacoes import notificar
from core.permissions import exigir_professor, turma_do_membro

User = get_user_model()
AUSENTE_APOS = timedelta(seconds=15)
TIPOS_SINAL = {'offer', 'answer', 'ice', 'renegociar'}


def _nome(u):
    return u.name or u.email.split('@')[0]


def _mensagem(m, request=None):
    anexo = None
    if m.anexo and not m.apagada:
        url = m.anexo.url
        if request is not None and url.startswith('/'):
            url = request.build_absolute_uri(url)
        anexo = {
            'url': url,
            'tipo': m.anexo_tipo,
            'nome': m.anexo_nome,
            'tamanho': m.anexo_tamanho,
            'duracao': m.duracao,
        }
    return {
        'id': m.id,
        'autor': m.autor_id,
        'autor_nome': _nome(m.autor),
        'autor_foto': m.autor.foto or '',
        'texto': '' if m.apagada else m.texto,
        'apagada': m.apagada,
        'responde_a': m.responde_a_id,
        'criado_em': m.criado_em,
        'anexo': anexo,
        'reacoes': {} if m.apagada else (m.reacoes or {}),
    }


LIMITE_ANEXO = 15 * 1024 * 1024
ROTULO_ANEXO = {'imagem': '📷 Foto', 'audio': '🎤 Áudio'}
REACOES = ('👍', '❤️', '😂', '😮', '😢', '🙏')


def _tipo_anexo(arquivo):
    tipo = (getattr(arquivo, 'content_type', '') or '').lower()
    if tipo.startswith('image/'):
        return 'imagem'
    if tipo.startswith('audio/') or arquivo.name.lower().endswith(('.webm', '.ogg', '.mp3', '.m4a', '.wav')):
        return 'audio'
    return 'arquivo'


def _avisar_grupo(msg):
    """Uma notificação por turma até a pessoa abrir o grupo, para não encher o sino a cada mensagem."""
    turma = msg.turma
    ja_avisados = Notificacao.objects.filter(turma=turma, tipo=Notificacao.Tipo.MENSAGEM, lida=False).values_list(
        'usuario_id', flat=True
    )
    membros = User.objects.filter(matriculas__turma=turma).exclude(pk=msg.autor_id).exclude(pk__in=ja_avisados)
    notificar(
        membros,
        Notificacao.Tipo.MENSAGEM,
        f'Mensagens novas no grupo de {turma.nome}',
        f'{_nome(msg.autor)}: {msg.texto[:120] or ROTULO_ANEXO.get(msg.anexo_tipo, "📎 Arquivo")}',
        f'/turmas/{turma.id}/grupo',
        turma,
    )


class NovaMensagemSerializer(serializers.Serializer):
    turma = serializers.IntegerField()
    texto = serializers.CharField(max_length=4000, trim_whitespace=True, required=False, allow_blank=True, default='')
    chamada = serializers.IntegerField(required=False, allow_null=True)
    responde_a = serializers.IntegerField(required=False, allow_null=True)
    anexo = serializers.FileField(required=False, allow_null=True)
    duracao = serializers.FloatField(required=False, allow_null=True, min_value=0, max_value=3600)

    def validate(self, attrs):
        if not attrs.get('texto') and not attrs.get('anexo'):
            raise ValidationError({'texto': 'Escreva algo ou anexe um arquivo.'})
        anexo = attrs.get('anexo')
        if anexo and anexo.size > LIMITE_ANEXO:
            raise ValidationError({'anexo': 'O arquivo pode ter no máximo 15 MB.'})
        return attrs


class ConversaViewSet(GenericViewSet):
    """`GET ?turma=ID&depois=ID` lista; `POST` envia; `DELETE {id}` apaga a própria (ou qualquer, se professor)."""

    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    queryset = Mensagem.objects.none()

    def list(self, request):
        turma, _papel = turma_do_membro(request.user, request.query_params.get('turma'))
        chamada = request.query_params.get('chamada') or None
        qs = Mensagem.objects.filter(turma=turma, chamada_id=chamada).select_related('autor')
        depois = request.query_params.get('depois')
        antes = request.query_params.get('antes')
        if depois:
            itens = list(qs.filter(id__gt=int(depois))[:200])
        else:
            if antes:
                qs = qs.filter(id__lt=int(antes))
            itens = list(qs.order_by('-id')[:60])[::-1]
        if not chamada and itens:
            LeituraGrupo.objects.update_or_create(
                turma=turma, usuario=request.user, defaults={'ultima': max(m.id for m in itens)}
            )
            Notificacao.objects.filter(
                usuario=request.user, turma=turma, tipo=Notificacao.Tipo.MENSAGEM, lida=False
            ).update(lida=True)
        return Response([_mensagem(m, request) for m in itens])

    def create(self, request):
        entrada = NovaMensagemSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        dados = entrada.validated_data
        turma, _papel = turma_do_membro(request.user, dados['turma'])
        chamada = None
        if dados.get('chamada'):
            chamada = Chamada.objects.filter(pk=dados['chamada'], turma=turma).first()
            if chamada is None:
                raise ValidationError({'chamada': 'Chamada não encontrada.'})
        responde = None
        if dados.get('responde_a'):
            responde = Mensagem.objects.filter(pk=dados['responde_a'], turma=turma).first()
        anexo = dados.get('anexo')
        extras = {}
        if anexo:
            extras = {
                'anexo': anexo,
                'anexo_tipo': _tipo_anexo(anexo),
                'anexo_nome': anexo.name[:200],
                'anexo_tamanho': anexo.size or 0,
                'duracao': dados.get('duracao'),
            }
        msg = Mensagem.objects.create(
            turma=turma,
            chamada=chamada,
            autor=request.user,
            texto=dados.get('texto', ''),
            responde_a=responde,
            **extras,
        )
        if chamada is None:
            _avisar_grupo(msg)
        return Response(_mensagem(msg, request), status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def reagir(self, request, pk=None):
        """Liga ou desliga uma reação da pessoa na mensagem (uma reação por pessoa, como no WhatsApp)."""
        msg = Mensagem.objects.filter(pk=pk, apagada=False).select_related('turma').first()
        if msg is None or msg.turma.papel_de(request.user) is None:
            raise NotFound()
        emoji = request.data.get('emoji')
        if emoji not in REACOES:
            raise ValidationError({'emoji': 'Reação inválida.'})
        reacoes = {k: [u for u in v if u != request.user.id] for k, v in (msg.reacoes or {}).items()}
        tinha = request.user.id in (msg.reacoes or {}).get(emoji, [])
        if not tinha:
            reacoes.setdefault(emoji, []).append(request.user.id)
        msg.reacoes = {k: v for k, v in reacoes.items() if v}
        msg.save(update_fields=['reacoes'])
        return Response(_mensagem(msg, request))

    def destroy(self, request, pk=None):
        msg = Mensagem.objects.filter(pk=pk).select_related('turma').first()
        if msg is None or msg.turma.papel_de(request.user) is None:
            raise NotFound()
        if msg.autor_id != request.user.id and not msg.turma.eh_professor(request.user):
            raise PermissionDenied('Você só pode apagar as suas mensagens.')
        msg.apagada = True
        msg.save(update_fields=['apagada'])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['get'], url_path='nao-lidas')
    def nao_lidas(self, request):
        """Quantas mensagens do grupo cada turma tem que a pessoa ainda não viu."""
        turmas = Matricula.objects.filter(usuario=request.user).values_list('turma_id', flat=True)
        lido = dict(LeituraGrupo.objects.filter(usuario=request.user).values_list('turma_id', 'ultima'))
        saida = {}
        for tid in turmas:
            n = (
                Mensagem.objects
                .filter(turma_id=tid, chamada=None, id__gt=lido.get(tid, 0), apagada=False)
                .exclude(autor=request.user)
                .count()
            )
            if n:
                saida[tid] = n
        return Response(saida)


def convidar_por_email(turma, quem, emails):
    """Convida pessoas já cadastradas: notificação no site e e-mail com o link de entrada."""
    resultado = {'enviados': [], 'nao_cadastrados': [], 'ja_na_turma': []}
    limpos = []
    for bruto in emails:
        email = (bruto or '').strip().lower()
        if email and '@' in email and email not in limpos:
            limpos.append(email)
    link = f'/convite/{turma.codigo}'
    base = (settings.FRONTEND_URLS[0] if settings.FRONTEND_URLS else '').rstrip('/')
    for email in limpos[:50]:
        u = User.objects.filter(email__iexact=email).first()
        if u is None:
            resultado['nao_cadastrados'].append(email)
            continue
        if turma.papel_de(u):
            resultado['ja_na_turma'].append(email)
            continue
        Notificacao.objects.create(
            usuario=u,
            tipo=Notificacao.Tipo.CONVITE,
            titulo=f'{_nome(quem)} convidou você para {turma.nome}'[:200],
            texto=f'Código da turma: {turma.codigo}',
            link=link,
            turma=turma,
        )
        send_mail(
            f'Convite para a turma {turma.nome}',
            f'Olá, {_nome(u)}!\n\n{_nome(quem)} convidou você para a turma "{turma.nome}" na Sala.\n'
            f'Para entrar, abra {base}{link} ou use o código {turma.codigo}.\n',
            settings.DEFAULT_FROM_EMAIL,
            [u.email],
            fail_silently=True,
        )
        resultado['enviados'].append(email)
    return resultado


class NovaChamadaSerializer(serializers.Serializer):
    turma = serializers.IntegerField(required=False)
    atividade = serializers.IntegerField(required=False)
    titulo = serializers.CharField(max_length=200, required=False, allow_blank=True)


class ChamadaViewSet(GenericViewSet):
    permission_classes = [IsAuthenticated]
    queryset = Chamada.objects.none()

    def _chamada(self, pk):
        chamada = Chamada.objects.filter(pk=pk).select_related('turma', 'atividade').first()
        if chamada is None or chamada.turma.papel_de(self.request.user) is None:
            raise NotFound('Chamada não encontrada.')
        return chamada

    def _resumo(self, c):
        return {
            'id': c.id,
            'turma': c.turma_id,
            'turma_nome': c.turma.nome,
            'turma_cor': c.turma.cor,
            'atividade': c.atividade_id,
            'titulo': c.titulo,
            'iniciada_em': c.iniciada_em,
            'encerrada_em': c.encerrada_em,
            'ativa': c.ativa,
            'professor': c.turma.eh_professor(self.request.user),
            'pessoas': c.participantes.filter(saiu=False, visto_em__gte=timezone.now() - AUSENTE_APOS).count(),
        }

    def list(self, request):
        turmas = Matricula.objects.filter(usuario=request.user).values('turma_id')
        qs = Chamada.objects.filter(turma_id__in=turmas, encerrada_em=None).select_related('turma')
        if request.query_params.get('turma'):
            qs = qs.filter(turma_id=request.query_params['turma'])
        return Response([self._resumo(c) for c in qs[:20]])

    def retrieve(self, request, pk=None):
        return Response(self._resumo(self._chamada(pk)))

    def create(self, request):
        """Abre uma chamada (só professor). Se a atividade já tem uma chamada aberta, devolve ela."""
        entrada = NovaChamadaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        dados = entrada.validated_data
        atividade = None
        if dados.get('atividade'):
            atividade = Atividade.objects.filter(pk=dados['atividade']).select_related('turma').first()
            if atividade is None:
                raise ValidationError({'atividade': 'Atividade não encontrada.'})
            turma = atividade.turma
            if turma.papel_de(request.user) is None:
                raise NotFound()
            aberta = Chamada.objects.filter(atividade=atividade, encerrada_em=None).first()
            if aberta:
                return Response(self._resumo(aberta))
        else:
            turma, _papel = turma_do_membro(request.user, dados.get('turma'))
        exigir_professor(request.user, turma)
        titulo = dados.get('titulo') or (atividade.titulo if atividade else f'Chamada de {turma.nome}')
        chamada = Chamada.objects.create(turma=turma, atividade=atividade, titulo=titulo, criado_por=request.user)
        alunos = User.objects.filter(matriculas__turma=turma, matriculas__papel=Matricula.Papel.ALUNO)
        notificar(
            alunos,
            Notificacao.Tipo.AO_VIVO,
            f'A chamada "{titulo}" começou',
            turma.nome,
            f'/chamada/{chamada.id}',
            turma,
        )
        return Response(self._resumo(chamada), status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def sinal(self, request, pk=None):
        """Estado e sinais numa ida só: {mao, microfone, camera, tela, sinais, depois_sinal, depois_msg}."""
        chamada = self._chamada(pk)
        if not chamada.ativa:
            return Response({'encerrada': True, 'chamada': self._resumo(chamada)})
        agora = timezone.now()
        eu, criado = ParticipanteChamada.objects.get_or_create(chamada=chamada, usuario=request.user)
        if criado or eu.saiu or eu.visto_em < agora - AUSENTE_APOS or request.data.get('novo'):
            # Entrou (ou voltou): sinais antigos de uma conexão anterior não servem mais.
            SinalChamada.objects.filter(chamada=chamada).filter(Q(de=request.user) | Q(para=request.user)).delete()
            eu.entrou_em = agora
        eu.visto_em = agora
        eu.saiu = False
        for campo, chave in (
            ('mao_levantada', 'mao'),
            ('microfone', 'microfone'),
            ('camera', 'camera'),
            ('tela', 'tela'),
        ):
            if chave in request.data:
                setattr(eu, campo, bool(request.data[chave]))
        eu.save()

        presentes = {
            p.usuario_id: p
            for p in chamada.participantes.select_related('usuario').filter(
                saiu=False, visto_em__gte=agora - AUSENTE_APOS
            )
        }
        novos = []
        for s in (request.data.get('sinais') or [])[:50]:
            para = s.get('para')
            if s.get('tipo') in TIPOS_SINAL and para in presentes and para != request.user.id:
                novos.append(
                    SinalChamada(
                        chamada=chamada, de=request.user, para_id=para, tipo=s['tipo'], dados=s.get('dados') or {}
                    )
                )
        SinalChamada.objects.bulk_create(novos)

        depois_sinal = int(request.data.get('depois_sinal') or 0)
        recebidos = list(
            SinalChamada.objects.filter(chamada=chamada, para=request.user, id__gt=depois_sinal).values(
                'id', 'de_id', 'tipo', 'dados'
            )
        )
        depois_msg = int(request.data.get('depois_msg') or 0)
        msgs = Mensagem.objects.filter(chamada=chamada, id__gt=depois_msg).select_related('autor')[:100]
        professores = set(
            chamada.turma.matriculas.filter(papel=Matricula.Papel.PROFESSOR).values_list('usuario_id', flat=True)
        )
        return Response({
            'encerrada': False,
            'eu': request.user.id,
            'pessoas': [
                {
                    'id': uid,
                    'nome': _nome(p.usuario),
                    'foto': p.usuario.foto or '',
                    'professor': uid in professores,
                    'mao': p.mao_levantada,
                    'microfone': p.microfone,
                    'camera': p.camera,
                    'tela': p.tela,
                    'entrou_em': p.entrou_em,
                }
                for uid, p in presentes.items()
            ],
            'sinais': [{'id': s['id'], 'de': s['de_id'], 'tipo': s['tipo'], 'dados': s['dados']} for s in recebidos],
            'mensagens': [_mensagem(m, request) for m in msgs],
        })

    @action(detail=True, methods=['post'])
    def sair(self, request, pk=None):
        chamada = self._chamada(pk)
        ParticipanteChamada.objects.filter(chamada=chamada, usuario=request.user).update(saiu=True, mao_levantada=False)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'], url_path='abaixar-mao')
    def abaixar_mao(self, request, pk=None):
        chamada = self._chamada(pk)
        exigir_professor(request.user, chamada.turma)
        ParticipanteChamada.objects.filter(chamada=chamada, usuario_id=request.data.get('usuario')).update(
            mao_levantada=False
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'])
    def encerrar(self, request, pk=None):
        chamada = self._chamada(pk)
        exigir_professor(request.user, chamada.turma)
        chamada.encerrada_em = timezone.now()
        chamada.save(update_fields=['encerrada_em'])
        SinalChamada.objects.filter(chamada=chamada).delete()
        return Response(self._resumo(chamada))


__all__ = ['ChamadaViewSet', 'ConversaViewSet', 'convidar_por_email']
