"""
Notas da turma e boletim.

Cada atividade com valor (pontos) entra no período dela (ou no período cuja data cobre o prazo).
A nota do período depende do cálculo escolhido pelo professor:
  - média ponderada ou simples: porcentagem dos pontos conquistados, na escala da nota máxima;
  - soma: soma direta das notas do período.
A nota final junta os períodos (pelos pesos, pela média simples ou pela soma) e é comparada com a média de aprovação.
"""

from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

from .models import Atividade, Entrega, Matricula, Periodo, Turma

DUAS_CASAS = Decimal('0.01')


def _q(valor):
    return None if valor is None else Decimal(valor).quantize(DUAS_CASAS, rounding=ROUND_HALF_UP)


def _data_ref(atividade):
    quando = atividade.prazo or atividade.publicar_em or atividade.criado_em
    return timezone.localtime(quando).date() if quando else None


def periodo_da_atividade(atividade, periodos):
    """Período escolhido na atividade; se não houver, o período cujas datas cobrem o prazo dela."""
    if atividade.periodo_id:
        return next((p for p in periodos if p.id == atividade.periodo_id), None)
    data = _data_ref(atividade)
    if data:
        for p in periodos:
            if (p.inicio is None or p.inicio <= data) and (p.fim is None or data <= p.fim):
                return p
    return None


def _melhor_nota(entregas):
    """Maior nota entre as tentativas já corrigidas (ou com correção automática completa)."""
    notas = [e.nota for e in entregas if e.nota is not None]
    return max(notas) if notas else None


def _contas(turma):
    """Atividades que valem nota, já com o período resolvido."""
    periodos = list(turma.periodos.all())
    atividades = [
        a
        for a in turma.atividades.filter(status=Atividade.Status.PUBLICADA, pontos__gt=0).exclude(
            tipo=Atividade.Tipo.MATERIAL
        )
        if a.visivel_para_alunos
    ]
    atividades.sort(key=lambda a: (_data_ref(a) or timezone.localdate(), a.id))
    por_atividade = {a.id: periodo_da_atividade(a, periodos) for a in atividades}
    return periodos, atividades, por_atividade


def _nota_periodo(turma, itens):
    """itens: lista de (nota, pontos) das atividades que já contam."""
    if not itens:
        return None
    ganho = sum((n for n, _p in itens), Decimal(0))
    if turma.calculo_notas == Turma.Calculo.SOMA:
        return _q(min(ganho, turma.nota_maxima))
    total = sum((p for _n, p in itens), Decimal(0))
    return _q(ganho / total * turma.nota_maxima) if total else None


def _nota_final(turma, periodos, notas_periodo):
    com_nota = [(p, notas_periodo.get(p.id if p else None)) for p in periodos]
    com_nota = [(p, n) for p, n in com_nota if n is not None]
    if not com_nota:
        return None
    if turma.calculo_notas == Turma.Calculo.SOMA:
        return _q(sum((n for _p, n in com_nota), Decimal(0)))
    if turma.calculo_notas == Turma.Calculo.MEDIA_PONDERADA:
        pesos = sum(((p.peso if p else Decimal(1)) for p, _n in com_nota), Decimal(0))
        if pesos:
            return _q(sum(((p.peso if p else Decimal(1)) * n for p, n in com_nota), Decimal(0)) / pesos)
    return _q(sum((n for _p, n in com_nota), Decimal(0)) / len(com_nota))


def _situacao(turma, periodos, final):
    if final is None:
        return 'sem_notas'
    if final >= turma.media_aprovacao:
        return 'aprovado'
    fim = max((p.fim for p in periodos if p and p.fim), default=None)
    if fim and fim < timezone.localdate():
        return 'reprovado'
    return 'abaixo_da_media'


def notas_do_aluno(turma, aluno, contas=None, entregas=None):
    periodos, atividades, por_atividade = contas or _contas(turma)
    if entregas is None:
        entregas = list(Entrega.objects.filter(atividade__in=atividades, aluno=aluno))
    por_ativ = {}
    for e in entregas:
        por_ativ.setdefault(e.atividade_id, []).append(e)

    lista_periodos = periodos or [None]
    itens_por_periodo = {(p.id if p else None): [] for p in lista_periodos}
    atividades_out = []
    agora = timezone.now()
    for a in atividades:
        p = por_atividade.get(a.id)
        chave = p.id if p else None
        if periodos and chave is None:
            chave = 'fora'
        es = por_ativ.get(a.id, [])
        nota = _melhor_nota(es)
        if nota is not None:
            estado = 'corrigida'
        elif any(e.status != Entrega.Status.EM_ANDAMENTO for e in es):
            estado = 'aguardando'
        elif a.prazo and a.prazo < agora:
            estado = 'perdida'
            nota = Decimal(0)
        else:
            estado = 'pendente'
        if nota is not None and chave in itens_por_periodo:
            itens_por_periodo[chave].append((Decimal(nota), Decimal(a.pontos)))
        atividades_out.append(
            {
                'id': a.id,
                'titulo': a.titulo,
                'tipo': a.tipo,
                'pontos': str(a.pontos),
                'prazo': a.prazo,
                'periodo': p.id if p else None,
                'nota': None if nota is None else str(_q(nota)),
                'estado': estado,
            }
        )

    notas_periodo = {k: _nota_periodo(turma, v) for k, v in itens_por_periodo.items()}
    final = _nota_final(turma, lista_periodos, notas_periodo)
    return {
        'notas_periodos': {str(k) if k is not None else 'geral': (str(v) if v is not None else None) for k, v in notas_periodo.items()},
        'final': None if final is None else str(final),
        'situacao': _situacao(turma, periodos, final),
        'atividades': atividades_out,
    }


def config_turma(turma, periodos):
    return {
        'turma': turma.id,
        'turma_nome': turma.nome,
        'calculo_notas': turma.calculo_notas,
        'nota_maxima': str(turma.nota_maxima),
        'media_aprovacao': str(turma.media_aprovacao),
        'periodos': [
            {'id': p.id, 'nome': p.nome, 'peso': str(p.peso), 'inicio': p.inicio, 'fim': p.fim, 'ordem': p.ordem}
            for p in periodos
        ],
    }


def notas_da_turma(turma, *, aluno=None):
    """Para o professor (todos os alunos) ou para um aluno só."""
    contas = _contas(turma)
    periodos, atividades, _ = contas
    if aluno is not None:
        alunos = [aluno]
    else:
        alunos = [
            m.usuario
            for m in turma.matriculas.filter(papel=Matricula.Papel.ALUNO).select_related('usuario').order_by('usuario__name')
        ]
    todas = list(Entrega.objects.filter(atividade__in=atividades, aluno__in=alunos))
    por_aluno = {}
    for e in todas:
        por_aluno.setdefault(e.aluno_id, []).append(e)
    linhas = []
    for u in alunos:
        linha = notas_do_aluno(turma, u, contas, por_aluno.get(u.id, []))
        linha['aluno'] = {'id': u.id, 'nome': u.name or u.email.split('@')[0], 'email': u.email}
        linhas.append(linha)
    return {**config_turma(turma, periodos), 'alunos': linhas}


def boletim(usuario):
    """Notas de todas as turmas em que o usuário estuda."""
    turmas = Turma.objects.filter(
        matriculas__usuario=usuario, matriculas__papel=Matricula.Papel.ALUNO
    ).prefetch_related('periodos').order_by('arquivada', 'nome')
    out = []
    for turma in turmas:
        dados = notas_do_aluno(turma, usuario)
        out.append(
            {
                **config_turma(turma, list(turma.periodos.all())),
                'arquivada': turma.arquivada,
                'professor': turma.dono.name if turma.dono_id else '',
                **dados,
            }
        )
    return out


def salvar_periodos(turma, lista):
    """Substitui os períodos da turma pela lista enviada (mantém os ids que vierem)."""
    manter = []
    for ordem, item in enumerate(lista):
        dados = {
            'nome': str(item.get('nome') or f'Período {ordem + 1}')[:60],
            'ordem': ordem,
            'peso': Decimal(str(item.get('peso') or 1)),
            'inicio': item.get('inicio') or None,
            'fim': item.get('fim') or None,
        }
        pid = item.get('id')
        periodo = turma.periodos.filter(id=pid).first() if pid else None
        if periodo:
            for k, v in dados.items():
                setattr(periodo, k, v)
            periodo.save()
        else:
            periodo = Periodo.objects.create(turma=turma, **dados)
        manter.append(periodo.id)
    turma.periodos.exclude(id__in=manter).delete()
    return list(turma.periodos.all())
