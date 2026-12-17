"""
Separa um texto (colado, .txt, .md, .csv ou PDF) em questões no formato do bloco de questão.

Formatos reconhecidos no texto:
  1) Enunciado da questão            (também "1.", "Questão 1:", "Q1 -", "## 1")
  a) alternativa                     (também "A)", "(a)", "a.", "- [ ] texto", "- [x] texto" marca a certa)
  *b) alternativa certa              (asterisco antes ou depois também marca a certa)
  Resposta: b                        (também "Gabarito:", "Correta:", "R:")
  V ou F: "(V) afirmação" / "Resposta: V" / "Verdadeiro"
  Lacunas: "O [[for]] repete" vira questão de completar
  Sem alternativas: vira discursiva (a "Resposta:" vira a resposta esperada)
  "Pontos: 2" muda o valor da questão.

CSV: colunas enunciado, a, b, c, d, e, correta (letra ou número), pontos, tipo (opcionais).
"""

import csv
import io
import re

QUESTAO = re.compile(
    r'^\s*(?:#{1,4}\s*)?(?:quest[aã]o|q)?\s*(\d{1,3})\s*[\)\.\-:–—]\s*(.*)$', re.IGNORECASE
)
QUESTAO_SO_TITULO = re.compile(r'^\s*(?:#{1,4}\s*)?quest[aã]o\s*(\d{1,3})\s*$', re.IGNORECASE)
ALTERNATIVA = re.compile(r'^\s*(\*)?\s*(?:\(([a-hA-H])\)|([a-hA-H])\s*[\)\.\-])\s*(.+?)\s*(\*|\(correta\)|✓|✔)?\s*$')
ALT_MARKDOWN = re.compile(r'^\s*[-*]\s*\[( |x|X)\]\s*(.+)$')
RESPOSTA = re.compile(r'^\s*(?:resposta(?:\s+certa)?|gabarito|correta|r)\s*[:=\-]\s*(.+)$', re.IGNORECASE)
PONTOS = re.compile(r'^\s*(?:pontos|valor|vale)\s*[:=\-]\s*([\d.,]+)', re.IGNORECASE)
VF_LINHA = re.compile(r'^\s*\(\s*([VFvf])\s*\)\s*(.+)$')
LACUNA = re.compile(r'\[\[(.+?)\]\]')
LETRAS = 'abcdefgh'
MAX_QUESTOES = 300


def texto_do_pdf(arquivo):
    from pypdf import PdfReader

    leitor = PdfReader(arquivo)
    return '\n'.join((pagina.extract_text() or '') for pagina in leitor.pages[:60])


def _verdadeiro(valor):
    v = valor.strip().lower()
    if v in {'v', 'verdadeiro', 'verdadeira', 'true', 'certo', 'c'}:
        return True
    if v in {'f', 'falso', 'falsa', 'false', 'errado', 'e'}:
        return False
    return None


def _pontos(valor, padrao=1):
    try:
        return float(str(valor).replace(',', '.'))
    except (TypeError, ValueError):
        return padrao


def _montar(bruta):
    """Transforma o rascunho de uma questão em `dados` do bloco de questão."""
    enunciado = '\n'.join(bruta['enunciado']).strip()
    alternativas = bruta['alternativas']
    resposta = (bruta.get('resposta') or '').strip()
    pontos = bruta.get('pontos', 1)
    base = {'enunciado': enunciado, 'pontos': pontos, 'explicacao': ''}

    if LACUNA.search(enunciado):
        return {**base, 'modo': 'lacunas', 'enunciado': 'Complete as lacunas.', 'texto': enunciado}

    if alternativas:
        correta = next((i for i, a in enumerate(alternativas) if a['certa']), None)
        if correta is None and resposta:
            letra = resposta.strip().lower()[:1]
            if letra in LETRAS[: len(alternativas)]:
                correta = LETRAS.index(letra)
            elif resposta.strip().isdigit() and 1 <= int(resposta.strip()) <= len(alternativas):
                correta = int(resposta.strip()) - 1
        textos = [a['texto'] for a in alternativas]
        # Duas alternativas "Verdadeiro/Falso" viram questão de V ou F.
        if len(textos) == 2 and {t.strip().lower() for t in textos} <= {'verdadeiro', 'falso', 'v', 'f'}:
            vf = _verdadeiro(textos[correta]) if correta is not None else None
            return {**base, 'modo': 'verdadeiro_falso', 'respostaVf': vf if vf is not None else True}
        return {
            **base,
            'modo': 'multipla_escolha',
            'alternativas': [{'texto': t} for t in textos],
            'correta': correta if correta is not None else 0,
            'semGabarito': correta is None,
        }

    vf = bruta.get('vf')
    if vf is None and resposta:
        vf = _verdadeiro(resposta)
    if vf is not None:
        return {**base, 'modo': 'verdadeiro_falso', 'respostaVf': vf}
    return {**base, 'modo': 'discursiva', 'respostaEsperada': resposta}


def separar_texto(texto):
    """Lista de `dados` de questões encontradas no texto."""
    questoes = []
    atual = None

    def fechar():
        if atual and (atual['enunciado'] or atual['alternativas']):
            questoes.append(_montar(atual))

    for linha in (texto or '').replace('\r\n', '\n').split('\n'):
        if not linha.strip():
            continue
        m = QUESTAO_SO_TITULO.match(linha) or QUESTAO.match(linha)
        eh_alternativa = ALTERNATIVA.match(linha) or ALT_MARKDOWN.match(linha)
        if m and not (eh_alternativa and atual and atual['enunciado']):
            fechar()
            resto = m.group(2) if m.lastindex and m.lastindex >= 2 else ''
            atual = {'enunciado': [resto.strip()] if resto and resto.strip() else [], 'alternativas': []}
            vf = VF_LINHA.match(resto or '')
            if vf:
                atual['vf'] = _verdadeiro(vf.group(1))
                atual['enunciado'] = [vf.group(2)]
            if len(questoes) >= MAX_QUESTOES:
                break
            continue
        if atual is None:
            # Texto sem numeração: cada bloco que termina com "?" começa uma questão.
            atual = {'enunciado': [], 'alternativas': []}
        r = RESPOSTA.match(linha)
        if r:
            atual['resposta'] = r.group(1)
            continue
        p = PONTOS.match(linha)
        if p:
            atual['pontos'] = _pontos(p.group(1))
            continue
        md = ALT_MARKDOWN.match(linha)
        if md:
            atual['alternativas'].append({'texto': md.group(2).strip(), 'certa': md.group(1).lower() == 'x'})
            continue
        a = ALTERNATIVA.match(linha)
        if a and (atual['enunciado'] or atual['alternativas']):
            atual['alternativas'].append({'texto': a.group(4).strip(), 'certa': bool(a.group(1) or a.group(5))})
            continue
        vf = VF_LINHA.match(linha)
        if vf and not atual['alternativas']:
            atual['vf'] = _verdadeiro(vf.group(1))
            atual['enunciado'].append(vf.group(2))
            continue
        if atual['alternativas']:
            # Continuação da última alternativa (texto quebrado em duas linhas no PDF).
            atual['alternativas'][-1]['texto'] += ' ' + linha.strip()
        else:
            atual['enunciado'].append(linha.strip())
    fechar()
    return questoes[:MAX_QUESTOES]


def separar_csv(texto):
    leitor = csv.DictReader(io.StringIO(texto), delimiter=';' if texto.count(';') > texto.count(',') else ',')
    questoes = []
    for linha in leitor:
        linha = {(k or '').strip().lower(): (v or '').strip() for k, v in linha.items()}
        enunciado = linha.get('enunciado') or linha.get('pergunta') or linha.get('questao') or linha.get('questão')
        if not enunciado:
            continue
        alternativas = [linha[letra] for letra in LETRAS if linha.get(letra)]
        bruta = {
            'enunciado': [enunciado],
            'alternativas': [{'texto': t, 'certa': False} for t in alternativas],
            'resposta': linha.get('correta') or linha.get('resposta') or linha.get('gabarito') or '',
            'pontos': _pontos(linha.get('pontos'), 1),
        }
        questoes.append(_montar(bruta))
        if len(questoes) >= MAX_QUESTOES:
            break
    return questoes


def separar(texto='', arquivo=None, nome=''):
    """Escolhe o leitor pelo tipo do arquivo (ou trata como texto)."""
    nome = (nome or getattr(arquivo, 'name', '') or '').lower()
    if arquivo is not None:
        if nome.endswith('.pdf'):
            texto = texto_do_pdf(arquivo)
        else:
            bruto = arquivo.read()
            texto = bruto.decode('utf-8-sig', errors='replace') if isinstance(bruto, bytes) else str(bruto)
    if nome.endswith('.csv') or (texto and texto.splitlines()[0].lower().startswith(('enunciado', 'pergunta'))):
        return separar_csv(texto)
    return separar_texto(texto)
