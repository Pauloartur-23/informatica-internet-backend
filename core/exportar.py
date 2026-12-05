"""Conversão de blocos de atividade para Markdown (exportação)."""


def _questao(dados):
    linhas = [f'### Questão: {dados.get("enunciado", "")}']
    modo = dados.get('modo', 'discursiva')
    if modo == 'multipla_escolha':
        for i, alt in enumerate(dados.get('alternativas', [])):
            marca = '(x)' if i == dados.get('correta') else '( )'
            linhas.append(f'- {marca} {alt.get("texto", "")}')
    elif modo == 'verdadeiro_falso':
        linhas.append(f'Resposta: {"Verdadeiro" if dados.get("respostaVf") else "Falso"}')
    elif modo == 'programacao':
        linhas.extend([f'```{dados.get("linguagem", "")}', dados.get('codigoEsperado', ''), '```'])
    return [*linhas, '']


def _lista(dados):
    ordenada = dados.get('ordered', False)
    itens = [f'{i + 1}. {item}' if ordenada else f'- {item}' for i, item in enumerate(dados.get('items', []))]
    return [*itens, '']


CONVERSORES = {
    'text': lambda d: [d.get('content', ''), ''],
    'markdown': lambda d: [d.get('content', ''), ''],
    'heading': lambda d: [f'{"#" * d.get("level", 2)} {d.get("content", "")}', ''],
    'code': lambda d: [f'```{d.get("language", "")}', d.get('content', ''), '```', ''],
    'quote': lambda d: [f'> {d.get("content", "")}', ''],
    'divider': lambda d: ['---', ''],
    'list': _lista,
    'question': _questao,
}


def bloco_para_markdown(tipo, dados):
    """Linhas de Markdown de um bloco. Tipos sem equivalente viram uma linha em branco."""
    conversor = CONVERSORES.get(tipo)
    return conversor(dados) if conversor else ['']
