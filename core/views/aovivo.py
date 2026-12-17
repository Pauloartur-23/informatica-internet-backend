"""
Quiz ao vivo. O professor abre uma sessão a partir de uma atividade com questões objetivas,
projeta as perguntas e a turma responde pelo celular. A tela de cada um consulta o estado a cada segundo.
A resposta certa só sai do servidor depois que o professor fecha a pergunta.
"""

from django.db.models import Count, Sum
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from core.gabarito import sem_gabarito
from core.models import Atividade, Bloco, Matricula, RespostaAoVivo, SessaoAoVivo

MODOS_AO_VIVO = {'multipla_escolha', 'verdadeiro_falso'}
Estado = SessaoAoVivo.Estado


def _nome(u):
    return u.name or u.email.split('@')[0]


def _acertou(dados, resposta):
    if dados.get('modo') == 'multipla_escolha':
        try:
            return resposta is not None and int(resposta) == int(dados.get('correta', -1))
        except (TypeError, ValueError):
            return False
    return isinstance(resposta, bool) and resposta == bool(dados.get('respostaVf'))


def _restante(sessao):
    if sessao.estado != Estado.PERGUNTA or not sessao.pergunta_iniciada_em:
        return None
    passou = (timezone.now() - sessao.pergunta_iniciada_em).total_seconds()
    return max(0.0, sessao.segundos - passou)


def _ranking(sessao, limite=10):
    linhas = (
        sessao.respostas
        .values('aluno_id', 'aluno__name', 'aluno__email', 'aluno__foto')
        .annotate(pontos=Sum('pontos'))
        .order_by('-pontos', 'aluno__name')
    )
    certos = dict(
        sessao.respostas.filter(correta=True).values('aluno_id').annotate(n=Count('id')).values_list('aluno_id', 'n')
    )
    saida = []
    for i, linha in enumerate(linhas):
        saida.append({
            'posicao': i + 1,
            'aluno': linha['aluno_id'],
            'nome': linha['aluno__name'] or (linha['aluno__email'] or '').split('@')[0],
            'foto': linha['aluno__foto'] or '',
            'pontos': linha['pontos'] or 0,
            'acertos': certos.get(linha['aluno_id'], 0),
        })
    return saida if limite is None else saida[:limite]


class NovaSessaoSerializer(serializers.Serializer):
    atividade = serializers.PrimaryKeyRelatedField(queryset=Atividade.objects.all())
    segundos = serializers.IntegerField(min_value=5, max_value=120, default=20)


class AoVivoViewSet(GenericViewSet):
    permission_classes = [IsAuthenticated]
    queryset = SessaoAoVivo.objects.all()

    def get_queryset(self):
        turmas = Matricula.objects.filter(usuario=self.request.user).values('turma_id')
        return SessaoAoVivo.objects.select_related('turma', 'atividade').filter(turma_id__in=turmas)

    def _estado(self, sessao):
        user = self.request.user
        professor = sessao.turma.eh_professor(user)
        # Fecha sozinha quando o tempo acaba, para ninguém responder depois.
        if sessao.estado == Estado.PERGUNTA and _restante(sessao) == 0:
            sessao.estado = Estado.RESULTADO
            sessao.save(update_fields=['estado'])
        blocos = {b.id: b for b in Bloco.objects.filter(id__in=sessao.questoes)}
        dados = {
            'id': sessao.id,
            'turma': sessao.turma_id,
            'turma_nome': sessao.turma.nome,
            'atividade': sessao.atividade_id,
            'titulo': sessao.atividade.titulo,
            'estado': sessao.estado,
            'indice': sessao.indice,
            'total': len(sessao.questoes),
            'segundos': sessao.segundos,
            'restante': _restante(sessao),
            'papel': 'professor' if professor else 'aluno',
            'participantes': sessao.respostas.values('aluno').distinct().count(),
        }
        if 0 <= sessao.indice < len(sessao.questoes) and sessao.estado in {Estado.PERGUNTA, Estado.RESULTADO}:
            bloco = blocos.get(sessao.questoes[sessao.indice])
            d = bloco.dados if bloco else {}
            pergunta = {'id': bloco.id if bloco else None, **sem_gabarito(d)}
            respostas = sessao.respostas.filter(indice=sessao.indice)
            dados['responderam'] = respostas.count()
            if sessao.estado == Estado.RESULTADO:
                pergunta['correta'] = d.get('correta')
                pergunta['respostaVf'] = d.get('respostaVf')
                pergunta['explicacao'] = d.get('explicacao', '')
                contagem = {}
                for r in respostas.values_list('resposta', flat=True):
                    contagem[str(r).lower()] = contagem.get(str(r).lower(), 0) + 1
                dados['distribuicao'] = contagem
            dados['pergunta'] = pergunta
            if not professor:
                minha = respostas.filter(aluno=user).first()
                dados['minha_resposta'] = (
                    None
                    if not minha
                    else {
                        'resposta': minha.resposta,
                        **(
                            {'correta': minha.correta, 'pontos': minha.pontos}
                            if sessao.estado == Estado.RESULTADO
                            else {}
                        ),
                    }
                )
        mostrar_ranking = professor or sessao.estado in {Estado.RESULTADO, Estado.FIM}
        ranking = _ranking(sessao, limite=None)
        if mostrar_ranking:
            dados['ranking'] = ranking[:10] if sessao.estado != Estado.FIM else ranking
        if not professor:
            meu = next((r for r in ranking if r['aluno'] == user.id), None)
            dados['eu'] = meu or {'posicao': None, 'pontos': 0, 'acertos': 0}
        return dados

    @extend_schema(summary='Sessões ao vivo abertas', parameters=[OpenApiParameter('turma', int)])
    def list(self, request):
        qs = self.get_queryset().exclude(estado=Estado.FIM)
        if request.query_params.get('turma'):
            qs = qs.filter(turma_id=request.query_params['turma'])
        return Response([
            {
                'id': s.id,
                'turma': s.turma_id,
                'turma_nome': s.turma.nome,
                'titulo': s.atividade.titulo,
                'estado': s.estado,
            }
            for s in qs
        ])

    @extend_schema(summary='Abrir um quiz ao vivo a partir de uma atividade', request=NovaSessaoSerializer)
    def create(self, request):
        ser = NovaSessaoSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        atividade = ser.validated_data['atividade']
        if not atividade.turma.eh_professor(request.user):
            raise PermissionDenied('Só o professor abre o quiz ao vivo.')
        questoes = [
            b.id
            for b in Bloco.objects.filter(atividade=atividade, tipo='question').order_by('ordem', 'id')
            if (b.dados or {}).get('modo') in MODOS_AO_VIVO
        ]
        if not questoes:
            raise ValidationError('Essa atividade não tem questões de múltipla escolha ou verdadeiro/falso.')
        # Uma sessão aberta por turma: a anterior é encerrada.
        SessaoAoVivo.objects.filter(turma=atividade.turma).exclude(estado=Estado.FIM).update(
            estado=Estado.FIM, encerrado_em=timezone.now()
        )
        sessao = SessaoAoVivo.objects.create(
            turma=atividade.turma,
            atividade=atividade,
            professor=request.user,
            questoes=questoes,
            segundos=ser.validated_data['segundos'],
        )
        return Response(self._estado(sessao), status=status.HTTP_201_CREATED)

    @extend_schema(summary='Estado atual (consultado a cada segundo)')
    def retrieve(self, request, pk=None):
        return Response(self._estado(self.get_object()))

    @extend_schema(summary='Professor: abrir a próxima pergunta, mostrar a resposta ou encerrar', request=None)
    @action(detail=True, methods=['post'])
    def avancar(self, request, pk=None):
        sessao = self.get_object()
        if not sessao.turma.eh_professor(request.user):
            raise PermissionDenied('Só o professor controla o quiz.')
        acao = request.data.get('acao', 'proximo')
        if acao == 'encerrar' or sessao.estado == Estado.FIM:
            sessao.estado, sessao.encerrado_em = Estado.FIM, sessao.encerrado_em or timezone.now()
        elif sessao.estado == Estado.PERGUNTA:
            sessao.estado = Estado.RESULTADO
        elif sessao.indice + 1 >= len(sessao.questoes):
            sessao.estado, sessao.encerrado_em = Estado.FIM, timezone.now()
        else:
            sessao.indice += 1
            sessao.estado = Estado.PERGUNTA
            sessao.pergunta_iniciada_em = timezone.now()
        sessao.save()
        return Response(self._estado(sessao))

    @extend_schema(summary='Aluno: responder a pergunta aberta')
    @action(detail=True, methods=['post'])
    def responder(self, request, pk=None):
        sessao = self.get_object()
        user = request.user
        if not sessao.turma.matriculas.filter(usuario=user, papel=Matricula.Papel.ALUNO).exists():
            raise PermissionDenied('Só alunos da turma respondem.')
        restante = _restante(sessao)
        if sessao.estado != Estado.PERGUNTA or not restante:
            raise ValidationError('O tempo desta pergunta acabou.')
        if sessao.respostas.filter(aluno=user, indice=sessao.indice).exists():
            raise ValidationError('Você já respondeu esta pergunta.')
        bloco = Bloco.objects.get(id=sessao.questoes[sessao.indice])
        resposta = request.data.get('resposta')
        certo = _acertou(bloco.dados or {}, resposta)
        tempo_ms = int((sessao.segundos - restante) * 1000)
        # Acertar vale de 500 a 1000 pontos: quanto mais rápido, mais pontos.
        pontos = round(500 + 500 * (restante / sessao.segundos)) if certo else 0
        RespostaAoVivo.objects.create(
            sessao=sessao,
            aluno=user,
            indice=sessao.indice,
            resposta=resposta,
            correta=certo,
            pontos=pontos,
            tempo_ms=tempo_ms,
        )
        return Response(self._estado(sessao), status=status.HTTP_201_CREATED)
