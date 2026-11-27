"""Extracao de triplas Sujeito-Verbo-Objeto em PT-BR com spaCy.

Unica implementacao da extracao do projeto: importada pelos notebooks
01_extracao_svo e 03_rede_narrativa e pelos testes. Sem I/O de dados.

Convencoes:
- voz passiva e invertida para a forma ativa (agente -> verbo -> paciente);
  sem agente explicito, sujeito_no = AGENTE_IMPLICITO;
- negacao vira prefixo `nao-` em verbo_negado;
- o "no" de uma entidade (sujeito_no/objeto_no) e a entidade nomeada inteira
  quando houver, senao o lema do nucleo nominal; @mentions ficam como estao.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

AGENTE_IMPLICITO = "[agente implícito]"

PALAVRAS_NEGACAO = frozenset({"não", "nao", "nunca", "jamais", "nem", "tampouco", "sequer"})
PALAVRAS_RESTRITIVAS = frozenset({"só", "apenas", "somente"})
DEPS_SUJEITO = frozenset({"nsubj", "nsubj:pass"})
DEPS_OBJETO_DIRETO = frozenset({"obj"})
DEPS_OBJETO_OBLIQUO = frozenset({"obl", "obl:arg"})
DEPS_CLAUSULA = frozenset({"acl", "acl:relcl", "advcl", "relcl"})
REGENCIAS = frozenset({
    ("investir", "em"), ("lutar", "por"),
    # Pares com preposicao exigida pelo verbo: o complemento vale como objeto. Lista fechada
    # (participar-de, cuidar-de, acreditar-em e precisar-de ficam fora: acerto baixo).
    ("contar", "com"), ("agradecer", "a"), ("sonhar", "com"),
})
PREPOSICOES_POR = frozenset({"por", "pelo", "pela", "pelos", "pelas"})
UNIDADES_TEMPORAIS = frozenset({
    "dia", "semana", "mês", "mes", "ano", "década", "decada", "século", "seculo",
    "hora", "minuto", "segundo", "madrugada", "manhã", "manha", "tarde", "noite",
})
# Nós que não são entidade: quantidade/medida ("mais de 920 km", "71%") e palavras funcionais
# (determinantes, quantificadores, contração quebrada) que o parser promove a objeto. Fica de fora o
# que é entidade real (`der`, `ceo`, `ceis`, `opa`, `muda`) ou tem leitura plausível (`todos`, `você`, `tudo`).
NOS_NAO_ENTIDADE = frozenset({
    "%", "km", "m²", "°", "metro", "metros", "quilômetro", "milhar", "total",
    "um", "cada", "quanto", "algum", "esse", "outro", "mais", "pouco", "aquele", "aquilo",
    "de o", "juntos", "unidos",
})
NUMERO_COM_UNIDADE_RE = re.compile(
    r"\d[\d.,/]*(?:\s?(?:h|hs|hrs|%|º|ª|°|km|m²|m|mil|milhão|milhões|bilhão|bilhões))?")
PRONOMES_DE_PRIMEIRA_PESSOA = frozenset({"eu", "nós", "nos", "me", "mim"})


def _normalizar_alias(texto: str) -> str:
    return re.sub(r"\s+", " ", str(texto).strip().casefold())


def slug_governador(nome: str) -> str:
    """Slug ASCII estável para identificar a persona de cada governador."""
    ascii_nome = unicodedata.normalize("NFKD", str(nome)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "", ascii_nome.casefold())


# Títulos de cargo/tratamento que aparecem antes de nome próprio. Lista fechada.
TITULOS_DE_CARGO = frozenset({
    "presidente", "governador", "governadora", "prefeito", "prefeita",
    "senador", "senadora", "deputado", "deputada", "dep", "dep.",
    "ministro", "ministra", "secretário", "secretária", "coronel", "cel", "cel.",
    "major", "delegado", "delegada", "vereador", "vereadora",
    "dr", "dr.", "dra", "dra.", "sr", "sr.", "sra", "sra.",
    "prof", "prof.", "profa", "profa.", "gov", "gov.",
})
# Depois do título, estas palavras indicam cargo ou órgão ('ministro da pesca'), não nome.
CONECTORES_DE_CARGO = frozenset({"de", "da", "do", "das", "dos", "e", "em", "no", "na", "nos", "nas"})


def sem_titulo_de_cargo(no: str) -> str:
    """Nó sem o título inicial quando o resto é um nome ('presidente lula' -> 'lula')."""
    partes = str(no).split()
    if len(partes) < 2 or partes[0] not in TITULOS_DE_CARGO or partes[1] in CONECTORES_DE_CARGO:
        return no
    return " ".join(partes[1:])


def no_da_rede(no: str, sintagma: str, governador: Optional[str], aliases=()) -> str:
    """Normaliza autorreferências, aliases explícitos e títulos de cargo só na camada da rede."""
    if not governador or not str(governador).strip():
        return no
    no = sem_titulo_de_cargo(no)
    no_norm = _normalizar_alias(no)
    sintagma_norm = _normalizar_alias(sintagma)
    if no_norm in PRONOMES_DE_PRIMEIRA_PESSOA or sintagma_norm in PRONOMES_DE_PRIMEIRA_PESSOA:
        return f"persona:{slug_governador(governador)}"
    if no_norm == "gente" and sintagma_norm == "a gente":
        return f"persona:{slug_governador(governador)}"
    if isinstance(aliases, str):
        aliases = (aliases,)
    aliases_norm = {_normalizar_alias(alias) for alias in aliases if alias}
    if no_norm in aliases_norm or sintagma_norm in aliases_norm:
        return f"persona:{slug_governador(governador)}"
    return no


def no_nao_entidade(no: str) -> bool:
    """Marca nó que é quantidade ou palavra funcional, não ator nem coisa ("24h", "4,5", "km", "cada").

    Número (com unidade colada opcional) e a lista fechada `NOS_NAO_ENTIDADE`. `pe-145`, `cop28`,
    `enem 2024` e `r$` são entidades e ficam. A tripla bruta é preservada; só a rede a descarta."""
    valor = str(no).strip().lower()
    return valor in NOS_NAO_ENTIDADE or NUMERO_COM_UNIDADE_RE.fullmatch(valor) is not None


def no_temporal(no: str) -> bool:
    """Marca unidade temporal isolada ou ano de quatro dígitos inteiro."""
    valor = str(no).strip().lower()
    return valor in UNIDADES_TEMPORAIS or re.fullmatch(r"\d{4}", valor) is not None


def carregar_modelo(nome: str = "pt_core_news_lg"):
    """Carrega o modelo spaCy; erro claro se nao estiver instalado."""
    import spacy

    try:
        return spacy.load(nome)
    except OSError as e:
        raise OSError(
            f"Modelo spaCy '{nome}' nao encontrado. Na raiz do projeto: "
            f".venv/Scripts/python -m pip install -r requirements.txt"
        ) from e


def _sob_clausula_subordinada(t, token) -> bool:
    """True se algum ancestral de `t` (exclusive `token`) tem dep_ em DEPS_CLAUSULA.

    Sobe a cadeia de `head` ate `token`; para no proprio `token` sem julga-lo,
    entao o nucleo nunca se auto-exclui mesmo quando seu proprio head e uma
    oracao subordinada (comum quando `token` e o obj/nsubj de uma acl:relcl).
    """
    cur = t
    while cur != token:
        if cur.dep_ in DEPS_CLAUSULA:
            return True
        if cur.head == cur:
            break
        cur = cur.head
    return False


def _conjuntos_coordenados(token) -> List:
    """[token] mais todos os conjuntos coordenados (dep_='conj') encadeados
    a partir dele, ordenados pela posicao no texto (ex.: 'governo e a
    prefeitura' -> [governo, prefeitura]; suporta cadeias 'A, B e C').

    Percorre os filhos com dep_='conj' em largura (BFS) a partir de `token`.
    """
    resultado = [token]
    fila = [token]
    while fila:
        atual = fila.pop(0)
        for filho in atual.children:
            if filho.dep_ == "conj":
                resultado.append(filho)
                fila.append(filho)
    return sorted(resultado, key=lambda t: t.i)


def _grupo_coordenado(token) -> List:
    """O grupo coordenado inteiro (todos os membros, dep_='conj' entre si)
    que `token` integra, independente de qual membro `token` e -- sobe ate
    a raiz da cadeia de coordenacao antes de expandir com
    _conjuntos_coordenados.

    Necessario porque `token` pode ser o segundo (ou terceiro...) membro de
    uma coordenacao (dep_='conj'), nao so o primeiro/raiz; sem subir ate a
    raiz primeiro, _conjuntos_coordenados(token) so enxergaria conjuntos
    encadeados *depois* de `token`, perdendo os que vem antes dele no texto.
    """
    raiz = token
    while raiz.dep_ == "conj":
        raiz = raiz.head
    return _conjuntos_coordenados(raiz)


def _sob_coordenacao_irma(t, token) -> bool:
    """True se `t` pertence a um conjunto coordenado (dep_='conj') irmao de
    `token` -- ou seja, coordenado com o proprio `token`, nao um modificador
    coordenado dentro da propria frase de `token` (ex.: 'eficiente e
    transparente' em 'o governo eficiente e transparente' NAO deve ser
    excluido -- e coordenacao de adjetivos modificando 'governo', nao
    coordenacao de 'governo' com outra entidade).

    Sem isso, expandir_frase_nominal de um item coordenado ('governo' em 'o
    governo e a prefeitura') engoliria os demais no mesmo sintagma; e a
    versao ingenua (que so verificava dep_='conj' em qualquer ancestral,
    sem checar se esse ancestral e de fato irmao de `token`) truncava
    incorretamente coordenacoes aninhadas dentro do proprio sintagma de
    `token`, como a de adjetivos acima.
    """
    # Usa t.i (indice do token no doc) para membros, nao id()/is: spaCy pode
    # devolver um objeto Token novo a cada acesso a .head/.children mesmo
    # quando se refere ao mesmo token do doc (== funciona por indice, id()
    # nao: dois acessos ao mesmo filho via
    # token.children tem id() diferente, embora comparem iguais com ==).
    irmaos = {m.i for m in _grupo_coordenado(token) if m != token}
    if not irmaos:
        return False
    cur = t
    while cur != token:
        if cur.i in irmaos:
            return True
        if cur.dep_ == "cc" and cur.head.i in (irmaos | {token.i}):
            return True
        if cur.head == cur:
            break
        cur = cur.head
    return False


def expandir_frase_nominal(token) -> str:
    """Frase nominal completa do nucleo `token`, sem pontuacao nem oracoes subordinadas.

    Exclui um token do sintagma se qualquer ancestral entre ele e `token`
    (nao so o pai imediato) pertencer a uma oracao subordinada (DEPS_CLAUSULA);
    caso contrario netos de uma oracao excluida sobrevivem como fragmentos
    orfaos (ex: os determinantes do objeto dentro de uma acl:relcl).

    >>> expandir_frase_nominal(doc[1])  # 'governo' em "O governo federal aumentou..."
    'o governo federal'
    """
    tokens_subtree = sorted(token.subtree, key=lambda t: t.i)
    partes: List[str] = []
    for t in tokens_subtree:
        if t.pos_ == "PUNCT":
            continue
        if t != token and (_sob_clausula_subordinada(t, token) or _sob_coordenacao_irma(t, token)):
            continue
        partes.append(t.text)
    return " ".join(partes).strip().lower()


def detectar_entidade_nomeada(token, doc) -> str:
    """Texto (minusculo) da entidade nomeada que contem `token`, ou ''."""
    for ent in doc.ents:
        if ent.start <= token.i < ent.end:
            return ent.text.lower()
    return ""


def _resolver_pronome_relativo(token):
    """Se `token` for o pronome relativo 'que' regendo uma oracao subordinada
    cujo antecedente e nominal, retorna o token do antecedente; caso
    contrario, retorna o proprio `token` inalterado.

    Cobre o caso dominante do corpus: 'que' como nsubj/obj do verbo de uma
    acl:relcl, cujo head e o substantivo antecedente (ex.: 'o programa que
    oferece bolsas' -> token 'que' resolve para 'programa'). Sem isso, 'que'
    vira o no de maior grau da rede -- artefato do parser, nao uma entidade
    da narrativa.

    Exige que o antecedente resolvido (verbo.head) seja NOUN/PROPN/PRON:
    sem essa guarda de POS,
    DEPS_CLAUSULA inclui 'advcl' (nao e oracao relativa) e mesmo sob
    'acl:relcl' o head pode ser outro VERBO (ex.: particípio de uma
    passiva perifrastica, 'esta sendo marcada'), nao o substantivo
    antecedente -- 'que' resolvia para um lema de verbo, pior que o 'que'
    generico porque parece uma entidade valida sem ser. Quando a guarda
    barra a resolucao, 'que' permanece nao-resolvido (limitacao conhecida).
    """
    if token.lemma_.lower() != "que":
        return token
    verbo = token.head
    if (verbo.dep_ in DEPS_CLAUSULA and verbo.head != verbo
            and verbo.head.pos_ in ("NOUN", "PROPN", "PRON")):
        return verbo.head
    # O parser às vezes liga a relativa como advcl ('a obra, que vai fortalecer a
    # região'): o antecedente é o substantivo logo antes de 'que' (pulando a
    # vírgula). Verbo em 1ª/2ª pessoa indica clivagem ('é com trabalho que
    # vamos...'), não relativa, e fica sem resolver.
    if verbo.dep_ == "advcl" and token.i > 0:
        anterior = token.doc[token.i - 1]
        if anterior.text == "," and token.i > 1:
            anterior = token.doc[token.i - 2]
        pessoas = [p for t in [verbo] + [f for f in verbo.children if f.dep_ == "aux"] for p in t.morph.get("Person")]
        if anterior.pos_ in ("NOUN", "PROPN") and not any(p in ("1", "2") for p in pessoas):
            return anterior
    return token


# Nos cuja label nunca representa um ator narrativo especifico (lista fechada, conferida em
# sentencas reais):
#   "que"     -- residual do pronome relativo quando o antecedente e outro VERBO (a guarda de POS
#                de _resolver_pronome_relativo bloqueia a resolucao)
#   "quem"    -- relativa livre: sem antecedente nominal, junta grupos distintos
#   "simbora" -- interjeicao anexada como sujeito por erro do parser
#   "bora"    -- forma reduzida de "simbora"
#   "o"       -- pronome demonstrativo/clitico sem antecedente na frase ("o que importa e ...")
#   "isso"    -- anaforico: remete a uma ideia dita antes, nao a uma entidade nomeavel
NOS_GENERICOS_CONHECIDOS = frozenset({"que", "quem", "simbora", "bora", "o", "isso"})


# Verbo leve + objeto = locução que o guia manda não anotar ("fazer parte",
# "dar início", "ter ideia"). Lista fechada; o nó bruto fica, a rede descarta.
LOCUCOES_VERBAIS = frozenset({
    ("fazer", "parte"), ("dar", "ré"), ("ter", "pressa"), ("dar", "passo"),
    ("fazer", "diferença"), ("fazer", "questão"), ("dar", "início"), ("dar", "seguimento"),
    ("ter", "certeza"), ("ter", "dúvida"), ("ter", "honra"), ("ter", "orgulho"),
    ("tomar", "decisão"), ("tomar", "conta"), ("fazer", "anúncio"), ("fazer", "entrega"),
})


def locucao_verbal(verbo: str, objeto_no: str) -> bool:
    """True se (verbo, objeto) é uma locução verbal da lista fechada; aceita 'nao-<verbo>'."""
    return (str(verbo).replace("nao-", "", 1), objeto_no) in LOCUCOES_VERBAIS


def no_generico(no: str) -> bool:
    """True se `no` (ja passado por no_da_entidade) e um dos nos de baixa
    informacao conhecidos -- nunca representa um ator especifico da
    narrativa, so um artefato sintatico ou uma referencia anaforica sem
    antecedente resolvivel numa unica sentenca. Ver NOS_GENERICOS_CONHECIDOS
    para o criterio de inclusao nesta lista.

    Nao alterar a guarda de
    POS de _resolver_pronome_relativo para excluir PRON -- isso so
    devolveria o problema para "que" (ja coberto acima) sem eliminar o
    mecanismo irmao, em que "o"/"isso" aparecem como sujeito/objeto literal
    sem nenhuma resolucao de pronome relativo envolvida. Estender esta
    lista neutraliza os dois mecanismos com uma linha cada.
    """
    return no in NOS_GENERICOS_CONHECIDOS


def limpar_pontuacao_no(no: str) -> str:
    """Remove sinais de fim de frase que o NER inclui no nome da entidade."""
    return str(no).rstrip(".!?…;:, ")


# Papéis que aparecem antes de um nome próprio ("o engenheiro Igor Ribeiro", "a empresa EDP"): o nó
# é a pessoa/organização, não o papel, para que dois ministros ou duas empresas diferentes não virem
# o mesmo nó.
PAPEIS_COM_NOME = frozenset({
    "engenheiro", "diretor", "líder", "padre", "comandante", "juiz",
    "vice-presidente", "vice", "desembargador", "embaixador", "professor", "primeira-dama",
    "ex-governador", "judoca", "mestre", "amigo", "empresa",
})


def _nome_apos_cargo(token, doc) -> Optional[str]:
    """Entidade da pessoa/organização quando `token` é um papel seguido de nome (`appos` PROPN)."""
    if token.lemma_.lower() not in (TITULOS_DE_CARGO | PAPEIS_COM_NOME):
        return None
    for f in token.children:
        if f.dep_ == "appos" and f.pos_ == "PROPN":
            ent = detectar_entidade_nomeada(f, doc)
            if ent:
                return ent
    return None


def _singular_de_plural_irregular(lema: str, forma: str, vocab) -> str:
    """Singular de plural em -ões/-ães que o modelo deixou sem lema ('escrivães' -> 'escrivão').

    Só age quando o lema é igual à forma (o modelo não lematizou) e o singular existe no vocabulário.
    """
    if lema != forma:
        return lema
    for fim in ("ões", "ães"):
        if lema.endswith(fim):
            candidato = lema[: -len(fim)] + "ão"
            if vocab.has_vector(candidato):
                return candidato
    return lema


def no_da_entidade(token, doc) -> str:
    """Regra do no da rede: @mention literal > entidade nomeada > lema do nucleo.

    Pronome relativo 'que' e resolvido para o antecedente antes da regra
    (ver _resolver_pronome_relativo) -- sem isso, 'que' domina a rede como
    um artefato do parser em vez de uma entidade real.
    """
    if token.text.startswith("@"):
        return limpar_pontuacao_no(token.text.lower())
    token = _resolver_pronome_relativo(token)
    nome = _nome_apos_cargo(token, doc)
    if nome:
        return limpar_pontuacao_no(nome)
    ent = detectar_entidade_nomeada(token, doc)
    if ent:
        return limpar_pontuacao_no(ent)
    return limpar_pontuacao_no(_singular_de_plural_irregular(token.lemma_.lower(), token.lower_, token.vocab))


class SujeitoOculto:
    """Sujeito nao expresso, inferido da 1a pessoa do verbo ('Assinei' -> eu).

    O portugues omite o sujeito com frequencia, e isso dificulta o
    processamento automatico (Freitas; Souza, 2021, via Caseli; Nunes, 2023,
    cap. 14). So a 1a pessoa e inferida: na 3a o referente e ambiguo.
    """
    __slots__ = ("no",)

    def __init__(self, no: str):
        self.no = no


def _primeira_singular_do_preterito(token) -> bool:
    """O modelo marca como 3ª pessoa parte dos pretéritos de 1ª ('assinei',
    'determinei', 'garanti'). Formas em '-ui/-ai/-oi' ('inclui', 'atrai') são 3ª de verdade."""
    forma = token.text.lower()
    if len(forma) < 4 or "Past" not in token.morph.get("Tense") or forma.startswith("@"):
        return False
    return forma.endswith("ei") or (forma.endswith("i") and not forma.endswith(("ui", "ai", "oi", "ói")))


def sujeito_oculto(verbo) -> Optional[SujeitoOculto]:
    """eu/nos pela morfologia de 1a pessoa do verbo finito ou do seu auxiliar
    finito ('Vamos garantir'); None se nao houver 1a pessoa."""
    for t in [verbo] + [f for f in verbo.children if f.dep_ == "aux"]:
        m = t.morph
        if "Fin" in m.get("VerbForm") and _primeira_singular_do_preterito(t):
            return SujeitoOculto("eu")
        if "Fin" in m.get("VerbForm") and "1" in m.get("Person"):
            if "Sing" in m.get("Number"):
                return SujeitoOculto("eu")
            if "Plur" in m.get("Number"):
                return SujeitoOculto("nós")
    return None


def _eh_vocativo(sujeito, verbo) -> bool:
    """Detecta nominal separado por vírgula antes de verbo em 1ª pessoa.

    O modelo às vezes marca o chamamento como ``nsubj`` ("Minha gente,
    assinamos"). Só descartamos núcleos nominais, nunca pronomes nem nomes
    próprios, e deixamos a morfologia verbal recuperar o sujeito oculto.
    """
    if sujeito.pos_ in ("PRON", "PROPN") or not sujeito_oculto(verbo):
        return False
    inicio = min(t.i for t in sujeito.subtree)
    return any(
        t.pos_ == "PUNCT" and t.text == ","
        for t in verbo.doc[inicio:verbo.i]
    )


def _eh_passiva(verbo) -> bool:
    return any(f.dep_ in ("aux:pass", "nsubj:pass") for f in verbo.children)


VERBOS_REFLEXIVOS_MEDIDOS = frozenset({"dedicar"})


def _se_passivo(verbo) -> bool:
    """Reconhece ``se`` passivo separado com sujeito paciente nominal.

    O modelo marca ``se`` como ``expl`` em "O futuro se constrói". Exclui
    sujeito pronominal e o verbo reflexivo observado ``dedicar-se``; a regra
    não cobre clíticos hifenizados.
    """
    if lema_verbo(verbo) in VERBOS_REFLEXIVOS_MEDIDOS:
        return False
    sujeitos = [f for f in verbo.children if f.dep_ == "nsubj"]
    if not sujeitos or any(s.pos_ == "PRON" for s in sujeitos):
        return False
    return any(
        f.lower_ == "se" and f.dep_ in ("obj", "expl")
        for f in verbo.children
    )


def _eh_negacao(token) -> bool:
    """Reconhece negação e exclui a construção restritiva ``não só``."""
    if token.dep_ != "advmod" or token.lemma_.lower() not in PALAVRAS_NEGACAO:
        return False
    restritivo = any(
        filho.dep_ in ("fixed", "advmod") and filho.lower_ in PALAVRAS_RESTRITIVAS
        for filho in token.children
    )
    # No modelo usado pelo projeto, ``não`` e ``só`` podem ser analisados
    # como advmods irmãos do verbo: ``não`` não terá ``só`` como filho.
    if not restritivo and token.head != token:
        restritivo = any(
            irmao != token
            and irmao.dep_ in ("fixed", "advmod")
            and irmao.lower_ in PALAVRAS_RESTRITIVAS
            for irmao in token.head.children
        )
    return not restritivo


# Verbos cujo objeto controla o infinitivo ('convenceram a menina a postar',
# 'me ajudar a celebrar'). Lista fechada: fora dela, um obj do regente nao e o
# sujeito do infinitivo ('Não tem preço ver a alegria' -> 'preço' nao ve nada).
VERBOS_CONTROLE_OBJETO = frozenset({
    "ajudar", "convencer", "convidar", "permitir", "deixar", "fazer", "ver", "ouvir",
    "ensinar", "obrigar", "autorizar", "levar",
})


# Verbos cujo objeto é quem faz a ação do gerúndio seguinte ("Vídeo mostra
# governadora falando"): o sujeito do gerúndio é o objeto, não o sujeito do verbo.
VERBOS_DE_EXIBICAO = frozenset({"mostrar", "ver", "ouvir", "flagrar", "observar"})


def _parece_subjuntivo(verbo) -> bool:
    """Presente do subjuntivo em 3ª pessoa. O modelo às vezes marca 'gere' como indicativo; a forma
    denuncia: o subjuntivo troca a vogal temática ('gera' -> 'gere'; 'oferece' -> 'ofereça')."""
    if "Sub" in verbo.morph.get("Mood"):
        return True
    # Tempo passado/imperfeito marcado pelo modelo não é presente do subjuntivo ('tinham', 'faziam').
    if set(verbo.morph.get("Tense")) & {"Past", "Imp", "Pqp", "Fut"}:
        return False
    forma, lema = verbo.lower_, lema_verbo(verbo)
    if lema.endswith("ar") and forma.endswith(("e", "em")) and not forma.endswith(("ue", "ie")):
        return True
    # Pretérito e imperfeito do indicativo terminam em -a/-am também ('receberam', 'fizeram', 'faziam'),
    # e o modelo às vezes não marca o tempo deles.
    return (lema.endswith(("er", "ir")) and forma.endswith(("a", "am"))
            and not forma.endswith(("ia", "iam", "eram", "iram", "oram")))


def _sujeito_temporal(sujeito) -> bool:
    """Sujeito que é unidade de calendário ou ano ('2024'): não age, não herda gerúndio."""
    valor = sujeito.no if isinstance(sujeito, SujeitoOculto) else sujeito.lower_
    return no_temporal(valor)


def _sujeitos_ativos(verbo, profundidade: int = 0) -> Tuple[List, bool]:
    """Sujeitos de um verbo na voz ativa (Token ou SujeitoOculto) e se foram
    herdados de outro verbo. Ordem: nsubj explicito > [conj] pessoa propria ou
    sujeitos do cabeca > [xcomp] obj ou sujeito do regente > sujeito oculto
    proprio."""
    if profundidade > 20:
        return [], False
    diretos = [
        f for f in verbo.children
        if f.dep_ == "nsubj" and not _eh_vocativo(f, verbo)
    ]
    if diretos:
        return [c for s in diretos for c in _conjuntos_coordenados(s)], False
    oculto = sujeito_oculto(verbo)
    # Verbo coordenado ('entregou ... e inaugurou'): com pessoa verbal propria
    # usa o sujeito oculto dela; senao herda os sujeitos do verbo-cabeca, que
    # nao pode estar na passiva (o sujeito dele seria o paciente). Subconjunto
    # das dependencias 'enhanced' que propagam dependentes compartilhados
    # entre conjuntos (Caseli; Nunes, 2023, cap. 6.6).
    if verbo.dep_ == "conj" and verbo.head.pos_ in ("VERB", "AUX"):
        # Lista de subjuntivos com vírgula ("para que X cresça, gere empregos"): o parser
        # liga `gere` ao verbo principal; o sujeito é o da subordinada irmã com `que`.
        if _parece_subjuntivo(verbo):
            irmaos = [f for f in verbo.head.children
                      if f.dep_ in ("ccomp", "advcl") and f.i < verbo.i and "Sub" in f.morph.get("Mood")
                      and any(m.dep_ == "mark" and m.lower_ == "que" for m in f.children)]
            sujeitos_irmaos = [c for f in irmaos for s_ in f.children
                               if s_.dep_ == "nsubj" for c in _conjuntos_coordenados(s_)]
            if sujeitos_irmaos:
                return sujeitos_irmaos, True
        if oculto:
            return [oculto], False
        if not _eh_passiva(verbo.head):
            herdados, _ = _sujeitos_ativos(verbo.head, profundidade + 1)
            if herdados:
                return herdados, True
    # Gerúndio adverbial ('beneficiando milhares de famílias', 'representando
    # Pernambuco'): em português o sujeito é o da oração principal. Se o regente
    # é predicativo ('Estou longe, participando'), vale o sujeito da cópula.
    if verbo.dep_ == "advcl" and "Ger" in verbo.morph.get("VerbForm"):
        regente = verbo.head
        if regente.pos_ not in ("VERB", "AUX"):
            regente = next((f for f in regente.children if f.dep_ == "cop"), None)
        if regente is not None and not _eh_passiva(regente):
            if lema_verbo(regente) in VERBOS_DE_EXIBICAO:
                # só quando o gerúndio vem colado ao objeto, sem pontuação: "mostra governadora falando"
                # ("Mostrei à área ..., mostrando" e "o antes e depois, ligando" seguem com o sujeito principal)
                objetos = [f for f in regente.children
                           if f.dep_ == "obj" and max(t.i for t in f.subtree) == verbo.i - 1]
                if objetos:
                    return [c for o in objetos for c in _conjuntos_coordenados(o)], True
            herdados, _ = _sujeitos_ativos(regente, profundidade + 1)
            herdados = [h for h in herdados if not _sujeito_temporal(h)]
            if herdados:
                return herdados, True
    # Verbo + infinitivo ('decidiu investir', 'convenceram a menina a postar'):
    # o sujeito vem do controlador no regente -- o obj, se o regente for verbo
    # de controle pelo objeto (VERBOS_CONTROLE_OBJETO), senao o sujeito do
    # regente (nsubj:xsubj nas dependencias enhanced).
    if verbo.dep_ == "xcomp":
        regente = verbo.head
        controla_pelo_objeto = lema_verbo(regente) in VERBOS_CONTROLE_OBJETO
        objetos_regente = [f for f in regente.children if f.dep_ == "obj"] if controla_pelo_objeto else []
        if objetos_regente:
            return [c for o in objetos_regente for c in _conjuntos_coordenados(o)], True
        if not _eh_passiva(regente):
            herdados, _ = _sujeitos_ativos(regente, profundidade + 1)
            if herdados:
                return herdados, True
    return ([oculto], False) if oculto else ([], False)


def detalhes_objeto(sintagma: str) -> tuple[str, str, str]:
    """Campos auditáveis do sintagma, sem alterar o nó usado na rede."""
    valor = re.search(r"\br\$\s*\d[\d.,]*(?:\s+(?:milhões|milhão|bilhões|bilhão|mil))?", sintagma,
                     flags=re.IGNORECASE)
    finalidade = re.search(r"\bpara\s+[^.!?;,]+", sintagma, flags=re.IGNORECASE)
    tipo_ordem = re.search(r"\bordem\s+de\s+(?:serviço|licitação)\b", sintagma,
                          flags=re.IGNORECASE)
    return (valor.group().strip() if valor else "",
            finalidade.group().strip() if finalidade else "",
            tipo_ordem.group().strip() if tipo_ordem else "")


class _Verbo(NamedTuple):
    """O que todas as triplas de um mesmo verbo compartilham."""
    lema: str
    negacao: bool
    sentenca: str    # texto original da sentenca
    doc: object

    @property
    def negado(self) -> str:
        """'nao-<lema>' quando negado; senao o proprio lema."""
        return f"nao-{self.lema}" if self.negacao else self.lema


def _tripla(suj, obj_tok, v: _Verbo, voz_passiva: bool, *, objeto_via_fallback: bool, sujeitos_multiplos: bool,
            objetos_multiplos: bool, sujeito_herdado: bool = False, objeto_regido: bool = False) -> Dict:
    oculto = isinstance(suj, SujeitoOculto)
    suj_tok = None if oculto else suj
    if oculto:
        sujeito_no = suj.no
    elif suj_tok is None:
        sujeito_no = AGENTE_IMPLICITO
    else:
        sujeito_no = no_da_entidade(suj_tok, v.doc)
    objeto_no = no_da_entidade(obj_tok, v.doc)
    # Sintagma de auditoria e NER seguem o mesmo referente do no: com 'que'
    # resolvido, mostram o antecedente (a sentenca original fica em `sentenca`).
    suj_ref = _resolver_pronome_relativo(suj_tok) if suj_tok is not None else None
    obj_ref = _resolver_pronome_relativo(obj_tok)
    objeto = expandir_frase_nominal(obj_ref)
    objeto_valor, objeto_finalidade, objeto_tipo_ordem = detalhes_objeto(objeto)
    return {
        "sujeito": expandir_frase_nominal(suj_ref) if suj_ref is not None else "",
        "sujeito_no": sujeito_no,
        "verbo": v.lema,
        "verbo_negado": v.negado,
        "objeto": objeto,
        "objeto_no": objeto_no,
        "objeto_valor": objeto_valor,
        "objeto_finalidade": objeto_finalidade,
        "objeto_tipo_ordem": objeto_tipo_ordem,
        "ner_sujeito": detectar_entidade_nomeada(suj_ref, v.doc) if suj_ref is not None else "",
        "ner_objeto": detectar_entidade_nomeada(obj_ref, v.doc),
        "sentenca": v.sentenca,
        "negacao": v.negacao,
        "voz_passiva": voz_passiva,
        "objeto_via_fallback": objeto_via_fallback,
        "objeto_regido": objeto_regido,
        "sujeitos_multiplos": sujeitos_multiplos,
        "objetos_multiplos": objetos_multiplos,
        "no_generico_sujeito": no_generico(sujeito_no),
        "no_generico_objeto": no_generico(objeto_no),
        "locucao_verbal": locucao_verbal(v.negado, objeto_no),
        "sujeito_oculto": oculto,
        "sujeito_herdado": sujeito_herdado,
        "no_temporal_sujeito": no_temporal(sujeito_no),
        "no_temporal_objeto": no_temporal(objeto_no),
        "no_nao_entidade_sujeito": no_nao_entidade(sujeito_no),
        "no_nao_entidade_objeto": no_nao_entidade(objeto_no),
    }


# Lemas que o pt_core_news_lg erra mesmo depois da correcao da maiuscula
# inicial -- lista fechada, uma entrada por forma observada no corpus.
# Nao adicionar por suposicao.
CORRECOES_LEMA = {
    "firmamos": "firmar", "recebi": "receber", "pude": "poder", "podemr": "poder",
    "cheganr": "chegar", "concluír": "concluir", "reconstruír": "reconstruir",
    "sintam": "sentir", "estive": "estar", "ficor": "ficar",
    "construír": "construir", "constróir": "construir", "sigo": "seguir",
    "agradeçar": "agradecer", "esqueçar": "esquecer", "dou": "dar",
    "levor": "levar", "perdi": "perder",
    # Irregulares que _lema_pela_forma nao resolve (chave = lema errado que o modelo devolve).
    "tive": "ter", "fizemos": "fazer", "façam": "fazer", "viemos": "vir",
    "sinto": "sentir", "sintar": "sentir", "confira": "conferir",
    "protejam": "proteger", "protejir": "proteger", "proteja": "proteger",
    "possamos": "poder", "fujor": "fugir", "repito": "repetir",
    # Lemas inexistentes devolvidos para particípios.
    "atendir": "atender", "promovir": "promover", "mantir": "manter",
}

# Formas observadas no corpus. Corrigir pela forma evita
# converter um futuro do subjuntivo genuíno ('se tiver', 'se trouxer').
CORRECOES_FORMA = {
    "tivemos": "ter", "trouxemos": "trazer", "demos": "dar",
    "sonhou": "sonhar", "perco": "perder", "reconstrói": "reconstruir",
    # Irregulares e subjuntivos que o modelo devolve como a própria forma.
    "fiz": "fazer", "faremos": "fazer", "fazermos": "fazer", "faríamos": "fazer", "amo": "amar",
    "vim": "vir", "venho": "vir", "siga": "seguir", "sigamos": "seguir", "vivi": "viver",
    "vivam": "viver", "regem": "reger", "virarmos": "virar", "gere": "gerar", "digam": "dizer",
    "diga": "dizer", "saímos": "sair", "provei": "provar", "lancei": "lançar",
    "tenhamos": "ter", "trocamos": "trocar", "vejo": "ver", "vejam": "ver",
    "alcancem": "alcançar", "perca": "perder", "aprendi": "aprender", "aprendam": "aprender",
    "cumprirmos": "cumprir", "restrinja": "restringir", "realizarmos": "realizar",
    "pudermos": "poder", "levo": "levar", "levarmos": "levar", "recebo": "receber",
    "ouça": "ouvir", "corríamos": "correr", "criarmos": "criar", "elegi": "eleger",
    "homenageio": "homenagear", "escolhi": "escolher", "quiserem": "querer",
    "influenciarmos": "influenciar",
}


# Terminacoes flexionais (a mais longa primeiro) usadas para reconstruir o
# infinitivo quando o lematizador erra ('chamei' -> 'chameir', 'conheci').
SUFIXOS_FLEXAO = ("amos", "emos", "imos", "ei", "eu", "iu", "am", "em", "o", "a", "e", "i")
TERMINACOES_INFINITIVO = ("ar", "er", "ir", "or", "ôr")
INFINITIVOS_POR_SUFIXO = {"eu": ("er",), "iu": ("ir",)}
FLEXOES_DE_INFINITIVO = frozenset({"ei", "ás", "á", "emos", "ão", "ia", "ias", "íamos", "iam"})
ACENTO_INFINITIVO = {"á": "ar", "ê": "er", "í": "ir"}


def _parece_infinitivo(lema: str, vocab) -> bool:
    return lema.endswith(TERMINACOES_INFINITIVO) and vocab.has_vector(lema)


def _radicais(radical: str, infinitivo: str) -> set:
    """Radical original e a variante ortografica que o infinitivo pede
    ('fiqu' -> 'fic', 'chegu' -> 'cheg', 'comec' -> 'começ' antes de -ar;
    'ofereç' -> 'oferec' antes de -er/-ir)."""
    variantes = {radical}
    if infinitivo == "ar":
        for de, para in (("qu", "c"), ("gu", "g"), ("c", "ç")):
            if radical.endswith(de):
                variantes.add(radical[: -len(de)] + para)
    elif radical.endswith("ç"):
        variantes.add(radical[:-1] + "c")
    return variantes


def _lema_pela_forma(forma: str, vocab) -> Optional[str]:
    """Infinitivo reconstruido pela terminacao da forma, aceito so se
    exatamente um candidato esta no vocabulario com vetor (os vetores tambem
    tem grafias erradas, entao ambiguidade = nao decidir)."""
    # Futuro e condicional conservam o infinitivo antes da desinência.
    for k in range(len(forma) - 1, 3, -1):
        prefixo, resto = forma[:k], forma[k:]
        if (prefixo.endswith(("ar", "er", "ir")) and resto in FLEXOES_DE_INFINITIVO
                and vocab.has_vector(prefixo)):
            return prefixo

    for sufixo in SUFIXOS_FLEXAO:
        radical = forma[: -len(sufixo)]
        if not forma.endswith(sufixo) or len(radical) < 3:
            continue
        candidatos = {
            r + inf
            for inf in INFINITIVOS_POR_SUFIXO.get(sufixo, ("ar", "er", "ir"))
            for r in _radicais(radical, inf)
        }
        validos = {
            c for c in candidatos
            if vocab.has_vector(c) and "çe" not in c and "çi" not in c
        }
        if len(validos) == 1:
            return validos.pop()
        if validos:
            return None
    return None


# Ênclise hifenizada: o tokenizador mantém 'Destacaram-se' como um token e o
# lematizador devolve a própria forma. Reconstrói o infinitivo da parte antes
# do hífen.
ENCLISE_RE = re.compile(
    r"^(?P<base>[a-zà-ÿ]{2,}?)-(?P<cl>me|te|se|nos|vos|lhe|lhes|o|a|os|as|lo|la|los|las)$"
)
# 'recebê-lo', 'torná-la', 'expandi-lo': a base é o infinitivo sem o -r final.
INFINITIVO_DO_ACENTO = {"á": "ar", "ê": "er", "ô": "or", "í": "ir"}
# (terminação da base, infinitivos possíveis), da mais longa para a mais curta.
TERMINACOES_ENCLISE = (
    ("aram", ("ar",)), ("eram", ("er",)), ("iram", ("ir",)),
    ("ando", ("ar",)), ("endo", ("er",)), ("indo", ("ir",)),
    ("amos", ("ar",)), ("emos", ("er", "ar")), ("imos", ("ir",)),
    ("ou", ("ar",)), ("eu", ("er",)), ("iu", ("ir",)),
    ("am", ("ar",)), ("em", ("er", "ar")),
    ("a", ("ar", "er", "ir")), ("e", ("er", "ar", "ir")), ("o", ("ar", "er", "ir")),
)
# Irregulares que a terminação não resolve.
ENCLISE_IRREGULAR = {"leia": "ler", "sinto": "sentir"}


def lema_da_enclise(forma: str, vocab) -> Optional[str]:
    """Infinitivo de um verbo com pronome oblíquo hifenizado, ou None.

    Só decide quando há exatamente um infinitivo com vetor no vocabulário;
    palavra composta ('guarda-chuva') e forma ambígua devolvem None, e o
    chamador segue com o lema do modelo.
    """
    m = ENCLISE_RE.match(forma)
    if not m:
        return None
    base, clitico = m["base"], m["cl"]
    if clitico in ("lo", "la", "los", "las"):
        if base[-1] in INFINITIVO_DO_ACENTO:
            return base[:-1] + INFINITIVO_DO_ACENTO[base[-1]]
        return base + "r" if base.endswith("i") else None
    if base in ENCLISE_IRREGULAR:
        return ENCLISE_IRREGULAR[base]
    if base in CORRECOES_FORMA:
        return CORRECOES_FORMA[base]
    if base.endswith(("ar", "er", "ir")) and vocab.has_vector(base):
        return base
    for terminacao, infinitivos in TERMINACOES_ENCLISE:
        radical = base[: -len(terminacao)]
        if not base.endswith(terminacao) or len(radical) < 2:
            continue
        validos = list(dict.fromkeys(
            r + inf for inf in infinitivos for r in sorted(_radicais(radical, inf))
            if vocab.has_vector(r + inf)
        ))
        if len(validos) == 1:
            return validos[0]
        if validos:
            return None
    return None


def lema_verbo(token) -> str:
    """Lema do verbo em minuscula, com CORRECOES_LEMA aplicada; se o lema
    nao parece um infinitivo conhecido, tenta reconstrui-lo pela forma."""
    forma = token.text.lower()
    if forma in CORRECOES_FORMA:
        return CORRECOES_FORMA[forma]
    lema_enclise = lema_da_enclise(forma, token.vocab)
    if lema_enclise:
        return lema_enclise
    lema = token.lemma_.lower()
    if " " in lema:
        lema = lema.split()[0]
        if lema[-1:] in ACENTO_INFINITIVO:
            lema = lema[:-1] + ACENTO_INFINITIVO[lema[-1]]
    lema = CORRECOES_LEMA.get(lema, lema)
    if lema.endswith("ír"):
        lema = lema[:-2] + "ir"
    lema_por_forma = _lema_pela_forma(token.text.lower(), token.vocab)
    if lema_por_forma and token.text.lower().endswith(tuple(FLEXOES_DE_INFINITIVO)):
        return lema_por_forma
    if _parece_infinitivo(lema, token.vocab):
        return lema
    return lema_por_forma or lema


# Pontuacao depois da qual uma maiuscula pode ser so inicio de frase.
FIM_DE_FRASE = frozenset(".!?:…")


def _minuscular(texto: str, posicoes) -> str:
    chars = list(texto)
    for i in posicoes:
        chars[i] = chars[i].lower()
    return "".join(chars)


def analisar(texto: str, nlp):
    """Doc do spaCy com a maiuscula inicial de verbos corrigida.

    O modelo, treinado em texto formal, erra verbo com maiuscula no inicio da
    frase ('Participei' -> lema 'participei'; 'Costuramos' -> PROPN/PER).
    Duas passagens seletivas: parseia; para cada sentenca cujo primeiro token
    alfabetico esta em maiuscula (nao em caixa alta, nao seguido de outra
    palavra com maiuscula -- nome proprio de varias palavras como 'Morar Bem'
    --, nao inicio de entidade de varios tokens -- 'Vale do São Francisco' --,
    e so no inicio do texto ou depois de . ! ? : ... -- o corte de sentenca da
    1a passagem erra, ex. 'Conheci dona | Nega'), tenta a minuscula e parseia de novo; a minuscula so fica onde o token vira
    VERB/AUX. Se nada fica, devolve a primeira analise. O texto ajustado tem
    o mesmo tamanho do original (so troca caractere de tamanho 1 por outro de
    tamanho 1), entao os indices de caractere coincidem.
    """
    doc = nlp(texto)
    candidatos = []
    for sent in doc.sents:
        tok = next((t for t in sent if t.is_alpha), None)
        if tok is None or not tok.text[0].isupper() or tok.text.isupper():
            continue
        if len(tok.text[0].lower()) != 1:
            continue
        prox = doc[tok.i + 1] if tok.i + 1 < len(doc) else None
        if prox is not None and prox.is_alpha and prox.text[0].isupper():
            continue
        if tok.ent_iob_ == "B" and prox is not None and prox.ent_iob_ == "I":
            continue
        antes = texto[:tok.idx].rstrip()
        if antes and antes[-1] not in FIM_DE_FRASE:
            continue
        candidatos.append(tok.idx)
    if not candidatos:
        return doc
    doc2 = nlp(_minuscular(texto, candidatos))
    por_posicao = {t.idx: t for t in doc2}
    manter = [i for i in candidatos if i in por_posicao and por_posicao[i].pos_ in ("VERB", "AUX")]
    if not manter:
        return doc
    if len(manter) == len(candidatos):
        return doc2
    return nlp(_minuscular(texto, manter))


def _cede_passiva_ao_xcomp(verbo) -> bool:
    """Modal + passiva ('A obra deve ser entregue pelo governo'): o parser poe
    o nsubj:pass no modal e o aux:pass/obl:agent no participio (xcomp). O
    modal cede o paciente ao participio e nao gera tripla propria."""
    filhos = list(verbo.children)
    return (any(f.dep_ == "nsubj:pass" for f in filhos)
            and not any(f.dep_ == "aux:pass" for f in filhos)
            and any(f.dep_ == "xcomp" and any(g.dep_ == "aux:pass" for g in f.children) for f in filhos))


def _pacientes_do_verbo(verbo) -> List:
    """nsubj:pass do verbo, ou do modal que o rege (modal + passiva)."""
    for v in (verbo, verbo.head if verbo.dep_ == "xcomp" else None):
        if v is None:
            continue
        pacientes = [c for s in v.children if s.dep_ == "nsubj:pass" for c in _conjuntos_coordenados(s)]
        if pacientes:
            return pacientes
    return []


def _multiplos_na_origem(sujeitos) -> bool:
    """Sujeito herdado vem de um verbo com dois sujeitos (erro do parser)?"""
    for s in sujeitos:
        if isinstance(s, SujeitoOculto):
            continue
        while s.dep_ == "conj" and s.head != s:
            s = s.head
        if sum(1 for c in s.head.children if c.dep_ == s.dep_) > 1:
            return True
    return False


def _alvo_do_participio(verbo):
    """Nucleo modificado por um participio reduzido ('ônibus entregues' ->
    ônibus); se o participio pende de um numero ('R$ 39,5 milhões
    investidos'), sobe ate o que o numero quantifica (R$)."""
    alvo = verbo.head
    while alvo.pos_ == "NUM" and alvo.dep_ in ("nummod", "flat") and alvo.head != alvo:
        alvo = alvo.head
    # O parser pode anexar o particípio ao complemento do nome: "agentes
    # das forças operativas nomeados". A concordância masculina plural
    # aponta para "agentes", não para o nmod feminino "forças".
    genero = verbo.morph.get("Gender")
    numero = verbo.morph.get("Number")
    if (alvo.dep_ == "nmod" and alvo.head != alvo and genero and numero
            and (alvo.morph.get("Gender") != genero or alvo.morph.get("Number") != numero)
            and alvo.head.morph.get("Gender") == genero
            and alvo.head.morph.get("Number") == numero):
        alvo = alvo.head
    return alvo


def _agente_passivo_valido(agente) -> bool:
    """Descarta oblíquos que o parser chamou de agente, mas são lugar/meio."""
    tem_por = any(f.dep_ == "case" and f.lower_ == "por" for f in agente.children)
    if not tem_por:
        return True
    if agente.lower_ == "meio":
        return False
    lugares = {"estado", "região", "país", "território", "cidade", "município"}
    return not (agente.lower_ in lugares and
                any(f.dep_ == "det" and f.lower_ in {"todo", "toda", "todos", "todas"}
                    for f in agente.children))


def _obl_regido(verbo, objeto) -> bool:
    """True se a preposição do oblíquo pertence a uma regência medida."""
    for caso in objeto.children:
        if caso.dep_ != "case":
            continue
        # O modelo lematiza a contração como duas palavras ('no' -> 'em o'): vale cada uma delas
        preposicoes = {caso.lower_, caso.lemma_.lower(), *caso.lemma_.lower().split()}
        if preposicoes & PREPOSICOES_POR:
            preposicoes.add("por")
        if any((lema_verbo(verbo), prep) in REGENCIAS for prep in preposicoes):
            return True
    return False


def extrair_svos_pt(texto: Optional[str], nlp) -> List[Dict]:
    """Extrai triplas SVO de um texto (uma ou mais sentencas).

    Para cada token VERB:
      1. negacao: filho advmod com lema em PALAVRAS_NEGACAO -> verbo_negado = 'nao-<lema>'
      2. passiva: filho aux:pass ou nsubj:pass
      3. sujeitos: filhos nsubj / nsubj:pass
      4. objetos: filhos obj; senão obl com regência medida; demais obl são fallback
      5. agentes da passiva: filhos obl:agent
    Ativa  : (sujeito, verbo, objeto) para cada par.
    Passiva: (agente, verbo, sujeito_gramatical) para cada par; sem agente,
             sujeito = '' e sujeito_no = AGENTE_IMPLICITO.
    Sem sujeito (ativa) ou sem objeto (ativa) -> nenhuma tripla.
    """
    if not texto or not isinstance(texto, str):
        return []
    texto_limpo = re.sub(r"\s+", " ", texto).strip()
    if not texto_limpo:
        return []

    doc = analisar(texto_limpo, nlp)
    triplas: List[Dict] = []
    # o Doc pode trazer a minuscula inicial trocada (mesmo tamanho): a sentenca sai do texto original
    fonte = texto_limpo

    for sentenca in doc.sents:
        sentenca_texto = fonte[sentenca.start_char:sentenca.end_char].strip()
        for token in sentenca:
            if token.pos_ == "VERB" and not _cede_passiva_ao_xcomp(token):
                triplas.extend(_triplas_do_verbo(token, sentenca_texto, doc))
    return triplas


def _triplas_do_verbo(token, sentenca_texto: str, doc) -> List[Dict]:
    """Triplas de um verbo: passivas (agente, verbo, paciente) ou ativas (sujeito, verbo, objeto)."""
    filhos = list(token.children)
    v = _Verbo(lema_verbo(token), any(_eh_negacao(f) for f in filhos), sentenca_texto, doc)

    sujeitos_diretos = [f for f in filhos if f.dep_ in DEPS_SUJEITO]
    sujeitos_multiplos = len(sujeitos_diretos) > 1
    sujeitos = [c for s in sujeitos_diretos for c in _conjuntos_coordenados(s)]
    agentes_marcados = [f for f in filhos if f.dep_ == "obl:agent"]
    voz_passiva, pacientes = _voz_passiva_e_pacientes(token, filhos, sujeitos, agentes_marcados)
    if voz_passiva:
        agentes = [f for f in agentes_marcados if _agente_passivo_valido(f)]
        return _triplas_passivas(v, pacientes, agentes, sujeitos_multiplos)
    return _triplas_ativas(token, filhos, v, sujeitos_multiplos)


def _voz_passiva_e_pacientes(token, filhos, sujeitos, agentes_marcados) -> Tuple[bool, list]:
    """Se o verbo esta na passiva e quais sao os pacientes (por padrao, os sujeitos gramaticais)."""
    voz_passiva = any(f.dep_ in ("aux:pass", "nsubj:pass") for f in filhos) or _se_passivo(token)
    pacientes = sujeitos
    # Participio coordenado a uma passiva ('foi entregue e inaugurada
    # pela prefeitura'): sem nsubj:pass proprio, herda o paciente.
    if (not voz_passiva and not sujeitos and token.dep_ == "conj"
            and "Part" in token.morph.get("VerbForm") and _eh_passiva(token.head)):
        voz_passiva, pacientes = True, _pacientes_do_verbo(token.head)
    if voz_passiva and not pacientes and token.dep_ == "xcomp":
        pacientes = _pacientes_do_verbo(token)
    # Participio reduzido com agente ('ônibus entregues pelo governo'):
    # acl + obl:agent sem aux:pass/nsubj:pass e uma passiva.
    if not voz_passiva and token.dep_ == "acl" and agentes_marcados:
        voz_passiva, pacientes = True, [_alvo_do_participio(token)]
    return voz_passiva, pacientes


def _triplas_passivas(v: _Verbo, pacientes, agentes_diretos, sujeitos_multiplos: bool) -> List[Dict]:
    """Sujeito gramatical = paciente; agente explicito (obl:agent) = sujeito logico.

    Sem agente, a tripla fica com sujeito vazio e ``AGENTE_IMPLICITO`` no no."""
    agentes = [c for a in agentes_diretos for c in _conjuntos_coordenados(a)]
    triplas = []
    for paciente in pacientes:
        for agente in agentes or [None]:
            t = _tripla(agente, paciente, v, True, objeto_via_fallback=False,
                        sujeitos_multiplos=sujeitos_multiplos, objetos_multiplos=False)
            if (agente is None or t["sujeito"]) and t["objeto"]:
                triplas.append(t)
    return triplas


def _triplas_ativas(token, filhos, v: _Verbo, sujeitos_multiplos: bool) -> List[Dict]:
    """Objeto direto; sem ele, oblíquo com regência medida; senão qualquer oblíquo (fallback)."""
    objetos_diretos = [
        f for f in filhos
        if f.dep_ in DEPS_OBJETO_DIRETO and f.lower_ != "se"
    ]
    obliquos = [f for f in filhos if f.dep_ in DEPS_OBJETO_OBLIQUO]
    obliquos_regidos = [f for f in obliquos if _obl_regido(token, f)]
    objeto_regido = not objetos_diretos and bool(obliquos_regidos)
    objeto_via_fallback = not objetos_diretos and not objeto_regido
    objetos_base = objetos_diretos or obliquos_regidos or obliquos
    objetos_multiplos = len(objetos_base) > 1
    objetos = [c for o in objetos_base for c in _conjuntos_coordenados(o)]

    sujeitos_ativos, herdado = _sujeitos_ativos(token)
    if herdado:
        sujeitos_multiplos = _multiplos_na_origem(sujeitos_ativos)
    triplas = []
    for suj in sujeitos_ativos:
        for obj in objetos:
            t = _tripla(suj, obj, v, False, objeto_via_fallback=objeto_via_fallback,
                        sujeitos_multiplos=sujeitos_multiplos, objetos_multiplos=objetos_multiplos,
                        sujeito_herdado=herdado, objeto_regido=objeto_regido)
            if (t["sujeito"] or t["sujeito_oculto"]) and t["objeto"]:
                triplas.append(t)
    return triplas


def resolver_ultima_saida(base_dir, arquivo: str) -> Optional[Path]:
    """Subpasta de `base_dir` cujo `arquivo` foi modificado por ultimo (latest-wins)."""
    base = Path(base_dir)
    if not base.exists():
        return None
    candidatos = [d for d in base.iterdir() if d.is_dir() and (d / arquivo).exists()]
    if not candidatos:
        return None
    return max(candidatos, key=lambda d: (d / arquivo).stat().st_mtime)
