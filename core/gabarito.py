"""
Gabarito das questões: o que precisa ficar escondido do aluno e a correção automática.
"""

import re
from decimal import ROUND_HALF_UP, Decimal

# Campos dos blocos de questão que revelam a resposta.
CAMPOS_GABARITO = {'correta', 'respostaVf', 'codigoEsperado', 'explicacao', 'respostaEsperada', 'pares', 'texto', 'itens'}

MODOS_AUTOMATICOS = {'multipla_escolha', 'verdadeiro_falso', 'associacao', 'lacunas', 'ordenar'}

LACUNA = re.compile(r'\[\[(.+?)\]\]')


def _ordem_neutra(lista):
    """Ordem que não entrega a resposta: alfabética (sempre igual para todos os alunos)."""
    return sorted((str(x) for x in lista), key=lambda t: t.casefold())


def sem_gabarito(dados):
    """Cópia dos dados de um bloco sem nenhum campo de resposta (com o que o aluno precisa para responder)."""
    dados = dados or {}
    limpo = {chave: valor for chave, valor in dados.items() if chave not in CAMPOS_GABARITO}
    modo = dados.get('modo')
    if modo == 'associacao':
        pares = [p for p in dados.get('pares') or [] if isinstance(p, dict)]
        limpo['colunaA'] = [str(p.get('a', '')) for p in pares]
        limpo['colunaB'] = _ordem_neutra(p.get('b', '') for p in pares)
    elif modo == 'lacunas':
        texto = str(dados.get('texto') or '')
        limpo['textoLacunas'] = LACUNA.sub('[[]]', texto)
        limpo['totalLacunas'] = len(LACUNA.findall(texto))
    elif modo == 'ordenar':
        limpo['itensEmbaralhados'] = _ordem_neutra(dados.get('itens') or [])
    return limpo


def _normal(t):
    return re.sub(r'\s+', ' ', str(t or '')).strip().casefold()


def _fracao_acertos(modo, dados, resposta):
    """De 0 a 1: quanto da questão o aluno acertou (questões com várias partes dão nota parcial)."""
    if modo == 'associacao':
        pares = [p for p in dados.get('pares') or [] if isinstance(p, dict)]
        if not pares or not isinstance(resposta, dict):
            return Decimal(0)
        certos = sum(1 for i, p in enumerate(pares) if _normal(resposta.get(str(i))) == _normal(p.get('b')))
        return Decimal(certos) / Decimal(len(pares))
    if modo == 'lacunas':
        esperadas = LACUNA.findall(str(dados.get('texto') or ''))
        if not esperadas or not isinstance(resposta, list):
            return Decimal(0)
        certos = 0
        for i, esperada in enumerate(esperadas):
            aceitas = {_normal(x) for x in esperada.split('|')}
            if i < len(resposta) and _normal(resposta[i]) in aceitas:
                certos += 1
        return Decimal(certos) / Decimal(len(esperadas))
    if modo == 'ordenar':
        itens = [str(x) for x in dados.get('itens') or []]
        if not itens or not isinstance(resposta, list):
            return Decimal(0)
        certos = sum(1 for i, item in enumerate(itens) if i < len(resposta) and _normal(resposta[i]) == _normal(item))
        return Decimal(certos) / Decimal(len(itens))
    return Decimal(0)


def pontos_da_questao(dados):
    try:
        return Decimal(str((dados or {}).get('pontos', 1)))
    except ArithmeticError:
        return Decimal(1)


def corrigir(blocos, respostas):
    """
    Corrige automaticamente as questões objetivas.

    Retorna (nota, total, correcao) onde correcao é {"<id>": {"acertou": bool|None, "pontos": "x"}}.
    Questões discursivas e de programação ficam com acertou=None (precisam do professor).
    """
    nota = Decimal(0)
    total = Decimal(0)
    correcao = {}
    respostas = respostas or {}

    for bloco in blocos:
        if bloco.tipo != 'question':
            continue
        dados = bloco.dados or {}
        valor = pontos_da_questao(dados)
        total += valor
        resposta = respostas.get(str(bloco.id))
        modo = dados.get('modo', 'discursiva')

        if modo not in MODOS_AUTOMATICOS:
            correcao[str(bloco.id)] = {'acertou': None, 'pontos': None}
            continue

        if modo in ('associacao', 'lacunas', 'ordenar'):
            fracao = _fracao_acertos(modo, dados, resposta)
            ganhos = (valor * fracao).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            nota += ganhos
            correcao[str(bloco.id)] = {'acertou': fracao == 1, 'pontos': str(ganhos)}
            continue

        if modo == 'multipla_escolha':
            try:
                acertou = resposta is not None and int(resposta) == int(dados.get('correta', -1))
            except (TypeError, ValueError):
                acertou = False
        else:
            acertou = isinstance(resposta, bool) and resposta == bool(dados.get('respostaVf'))

        ganhos = valor if acertou else Decimal(0)
        nota += ganhos
        correcao[str(bloco.id)] = {'acertou': acertou, 'pontos': str(ganhos)}

    return nota, total, correcao


def tem_questao_manual(blocos):
    return any(
        b.tipo == 'question' and (b.dados or {}).get('modo', 'discursiva') not in MODOS_AUTOMATICOS for b in blocos
    )
