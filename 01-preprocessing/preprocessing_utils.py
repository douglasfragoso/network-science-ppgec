"""Limpeza de texto do corpus Instagram anterior ao dependency parsing.

Unica implementacao deste tipo de limpeza no modulo 01-preprocessing --
mesmo padrao de 02-analise-narrativa/svo_utils.py: logica testavel fora do
notebook, o notebook so importa e aplica.
"""
from __future__ import annotations

import html
import re
from typing import Optional, Tuple

import emoji
import pandas as pd

MARCADOR_DESCRICAO_RE = re.compile(r"fim da descri[cç][aã]o[.!]?\s*$", re.IGNORECASE)
# Abertura: qualquer hashtag que comece com 'descri' (#DescricaoDoVideo,
# #DescricaoDaImagem, e os erros de digitacao reais #DescriçãDoVídeo,
# #DescriaçãoDoVídeo), a hashtag com espaco '#Descrição da Imagem:', ou o
# texto 'Descricao do video:' -- este so com dois-pontos, para nao casar
# prosa comum.
_TIPO_DESCRICAO = r"d[aeo]s? (?:v[ií]deos?|imagem|imagens|fotos?)"
ABERTURA_DESCRICAO_RE = re.compile(
    rf"(?:#descri[cç][aã]o {_TIPO_DESCRICAO}\s*:?"   # '#Descrição da Imagem:' (hashtag com espaco)
    r"|#descri\w*\s*:?"                               # '#DescriçãoDoVídeo', '#DescriaçãoDoVídeo'...
    rf"|\bdescri[cç][aã]o {_TIPO_DESCRICAO}\s*:)\s*",  # 'Descrição do vídeo:' (so com dois-pontos)
    re.IGNORECASE,
)
FIM_DESCRICAO_RE = re.compile(r"fim da descri[cç][aã]o\s*[.!]?", re.IGNORECASE)
HASHTAG_RE = re.compile(r"#\w+")
HASHTAG_INLINE_RE = re.compile(r"#(\w+)(?=\s+[a-zà-ÿ])")
_CAMELCASE_RE = re.compile(r"(?<=[a-zà-ÿ])(?=[A-ZÀ-Þ])")
# Linha de credito de foto/video ('📸 Nome / Secom', 'Foto: Nome') -- so conta
# como credito quando e uma linha propria no final, depois da descricao.
CREDITO_RE = re.compile(r"(?:📸|📷|🎥|fotos?\s*:|cr[eé]ditos?\s*:)", re.IGNORECASE)


def _inicio_cauda_da_legenda(texto: str, desde: int) -> int:
    """Indice onde comeca a cauda da legenda depois de uma descricao sem
    fecho: hashtags finais e linhas finais de credito, em qualquer ordem.

    Varre de tras para frente com ponteiros (linear no tamanho do texto).
    Nunca avanca alem de `desde`, entao a descricao nao
    pode ser engolida inteira.
    """
    i = len(texto)
    while True:
        while i > desde and texto[i - 1].isspace():
            i -= 1
        j = i
        while j > desde and not texto[j - 1].isspace():
            j -= 1
        if j > desde and HASHTAG_RE.fullmatch(texto, j, i):
            i = j
            continue
        linha = texto.rfind("\n", desde, i)
        if linha > desde and CREDITO_RE.match(texto[linha + 1:i].lstrip()):
            i = linha
            continue
        return i


def _separar_por_abertura(texto: str, abertura) -> Tuple[str, Optional[str]]:
    """Descricao = da abertura ate 'Fim da descricao' ou, sem fecho, ate o
    fim do texto -- exceto a cauda da legenda (hashtags e creditos finais).
    O que vem antes e depois da descricao fica no texto."""
    fim = FIM_DESCRICAO_RE.search(texto, abertura.end())
    if fim:
        fim_desc, depois = fim.start(), texto[fim.end():].strip()
    else:
        fim_desc = _inicio_cauda_da_legenda(texto, abertura.end())
        depois = texto[fim_desc:].strip()
    descricao = texto[abertura.end():fim_desc].strip()
    if not descricao:
        return texto, None
    antes = re.sub(r"[:\s]+$", "", texto[:abertura.start()])
    resto = "\n\n".join(p for p in (antes, depois) if p)
    return resto, descricao


def separar_descricao_acessibilidade(texto: str) -> Tuple[str, Optional[str]]:
    """Separa o texto de descricao visual de imagem/video (acessibilidade)
    da legenda autoral. Devolve (texto_sem_descricao, descricao_extraida),
    ou (texto, None) quando nao ha descricao a separar com seguranca.

    Opera sobre o texto BRUTO (antes de extrair hashtags). Duas regras:

    1. Com abertura (#DescricaoDoVideo e variantes, ou 'Descricao do video:'): a descricao vai da
       abertura ate o marcador 'Fim da descricao' ou, sem ele, ate o fim do texto exceto hashtags e
       creditos de foto finais. O que vem depois do marcador fica no texto.
    2. Sem abertura: se o texto termina no marcador 'Fim da descricao.',
       remove a ultima sentenca antes dele. Marcador no meio do texto sem abertura nao se aplica --
       mais seguro sub-remover do que sobre-remover.
    """
    if not texto:
        return texto, None
    abertura = ABERTURA_DESCRICAO_RE.search(texto)
    if abertura:
        return _separar_por_abertura(texto, abertura)
    if not MARCADOR_DESCRICAO_RE.search(texto):
        return texto, None
    sem_marcador = MARCADOR_DESCRICAO_RE.sub("", texto).rstrip()
    sentencas = re.split(r"(?<=[.!?])\s+", sem_marcador)
    if len(sentencas) < 2:
        return texto, None
    descricao = sentencas.pop()
    resto = " ".join(sentencas).rstrip()
    resto = re.sub(r"[:\s]+$", "", resto).strip()
    return resto, descricao


def remover_hashtags(texto: str, colapsar: bool = True) -> str:
    """Remove hashtags do texto do parser, preservando as inline como palavras.

    Uma hashtag seguida de palavra iniciada em minúscula faz parte da sintaxe
    (ex.: ``chegamos a #SátiroDias para``): remove ``#`` e separa CamelCase.
    As demais hashtags saem do texto; a coluna de hashtags é extraída à parte.

    ``colapsar=True`` (padrão) reduz qualquer sequência de espaços e quebras
    de linha a um espaço; ``False`` mantém as quebras para quem precisa delas
    depois (``limpar_texto`` no modo ``fronteira``).
    """
    texto = HASHTAG_INLINE_RE.sub(
        lambda m: _CAMELCASE_RE.sub(" ", m.group(1)), texto
    )
    texto = HASHTAG_RE.sub(" ", texto)
    return re.sub(r"\s+", " ", texto).strip() if colapsar else texto


def remover_duplicatas(df: pd.DataFrame, col: str, por: Optional[str] = None) -> pd.DataFrame:
    """Remove duplicatas exatas de `col`, opcionalmente dentro de cada grupo.

    Com ``por="governador"``, o mesmo texto publicado por governadores
    diferentes permanece uma ocorrência para cada um.
    """
    subset = [col] if por is None else [por, col]
    return df.drop_duplicates(subset=subset, keep="first").reset_index(drop=True)


# Quebra de linha que separa itens/títulos: a linha anterior termina em letra,
# dígito, fecha-parêntese/colchete, aspas ou porcentagem (sem pontuação final nem
# `;`/`,`/`:`), e a seguinte NÃO começa em minúscula (minúscula = continuação
# da mesma frase). \u2060 (word joiner) e \u200b (zero-width space) aparecem em
# bullets copiados do Instagram, entre a quebra e o item.
FRONTEIRA_QUEBRA_RE = re.compile(
    r'([\w)\]"”%])[ \t\u2060\u200b]*\n+[ \t\u2060\u200b]*(?=[^a-zà-ÿ\s])'
)


# Artigos, preposições e conjunções nunca encerram frase: a quebra depois delas
# é diagramação no meio de um nome ou locução ("Programa de\nFortalecimento").
PALAVRAS_QUE_NAO_ENCERRAM = frozenset({
    "a", "o", "as", "os", "um", "uma", "ao", "aos", "à", "às",
    "de", "da", "do", "das", "dos", "em", "na", "no", "nas", "nos",
    "para", "por", "com", "sem", "sob", "sobre", "pelo", "pela", "pelos", "pelas",
    "e", "ou", "mas", "que", "seu", "sua", "seus", "suas",
})


# Marca deixada no lugar do emoji (modo `fronteira`) para a regra de fim de frase.
MARCA_EMOJI = "\ufffc"
# Emoji usado como fim de frase ('novos investimentos 🤩 O aporte'): palavra, emoji,
# e a seguir maiúscula ou @. Minúscula ou número = a frase continua
# ('Inauguramos 🏥 22 leitos' não é fim de frase).
FRONTEIRA_EMOJI_RE = re.compile(
    r'([\w)\]"”%])[ \t\u2060\u200b]*\ufffc+[ \t\n\ufffc\u2060\u200b]*(?=[A-ZÀ-Þ@])'
)


def marcar_quebras_como_fronteira(texto: str) -> str:
    """Insere ``. `` onde uma quebra de linha ou um emoji (``MARCA_EMOJI``) separa
    itens sem pontuação final.

    Sem isso o texto vira uma frase só e o parser perde a fronteira (Caseli;
    Nunes, 2023, cap. 4.2.1). Precisa receber o texto com as quebras e já
    sem hashtags; os emojis chegam trocados por ``MARCA_EMOJI`` (ver ``limpar_texto``).
    """

    def marcar(m):
        if m.group(1) in "ªº":  # ordinal ('31ª Creche'), não fim de frase
            return m.group(0)
        palavra = re.search(r"(\w+)\W*$", m.string[: m.end(1)])
        if palavra and palavra.group(1).lower() in PALAVRAS_QUE_NAO_ENCERRAM:
            return m.group(0)
        return m.group(1) + ". "

    texto = FRONTEIRA_QUEBRA_RE.sub(marcar, texto)
    return FRONTEIRA_EMOJI_RE.sub(marcar, texto)


MODOS_QUEBRA_DE_LINHA = ("espaco", "fronteira")


def _colapsar_alongamento(texto: str) -> str:
    """Letras repetidas 3+ vezes -> 1 ("Muuuito" -> "Muito"); ! e ? repetidos -> 1.

    Dígitos e pontos ficam intactos (a regra antiga virava "1000" em "100" e
    "..." em ".."). Alongamento de só 2 letras ("Muuito") não é tratado.
    """
    texto = re.sub(r"([^\W\d_])\1{2,}", r"\1", texto)
    return re.sub(r"([!?])\1+", r"\1", texto)


def limpar_texto(
    texto: str,
    emoji_handling: str = "remove",
    hashtag_handling: str = "extract",
    quebra_de_linha: str = "espaco",
) -> str:
    """Limpeza do texto voltada ao dependency parser (spaCy).

    Preserva URLs e @mentions. Ordem: entidades HTML, hashtags, emoji,
    [fronteira de quebra de linha], alongamento de letras 3+ -> 1 e !/? repetidos -> 1,
    espaços múltiplos e quebras de linha -> 1 espaço.

    ``quebra_de_linha="espaco"`` reproduz a limpeza anterior byte a byte.
    ``"fronteira"`` tira hashtags sem colapsar as quebras e marca as fronteiras
    depois do emoji, para que linhas terminadas em emoji ou hashtag também
    ganhem ponto.
    """
    if quebra_de_linha not in MODOS_QUEBRA_DE_LINHA:
        raise ValueError(
            f"quebra_de_linha={quebra_de_linha!r} desconhecido; use um de {MODOS_QUEBRA_DE_LINHA}"
        )
    fronteira = quebra_de_linha == "fronteira"
    texto = html.unescape(str(texto))
    if hashtag_handling == "extract":
        texto = remover_hashtags(texto, colapsar=not fronteira)
    if emoji_handling == "remove":
        texto = emoji.replace_emoji(texto, replace=MARCA_EMOJI if fronteira else " ")
    elif emoji_handling == "demojize_pt":
        texto = emoji.demojize(texto, language="pt")
    elif emoji_handling == "demojize_en":
        texto = emoji.demojize(texto, language="en")
    if fronteira:
        texto = marcar_quebras_como_fronteira(texto)
        texto = texto.replace(MARCA_EMOJI, " ")
    texto = _colapsar_alongamento(texto)
    return re.sub(r"\s+", " ", texto).strip()
