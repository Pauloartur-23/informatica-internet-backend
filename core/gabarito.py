"""
Gabarito das questões: o que precisa ficar escondido do aluno e a correção automática.
"""

from decimal import Decimal

# Campos dos blocos de questão que revelam a resposta.
CAMPOS_GABARITO = {'correta', 'respostaVf', 'codigoEsperado', 'explicacao', 'respostaEsperada'}

MODOS_AUTOMATICOS = {'multipla_escolha', 'verdadeiro_falso'}


def sem_gabarito(dados):
    """Cópia dos dados de um bloco sem nenhum campo de resposta."""
    return {chave: valor for chave, valor in (dados or {}).items() if chave not in CAMPOS_GABARITO}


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
