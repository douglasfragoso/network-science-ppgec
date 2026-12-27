"""Recaptura de relacoes nas sentencas que o extrator SVO nao aproveitou.

Fluxo:
1. ``sentencas_do_corpus``: cada post vira sentencas (mesmo segmentador do extrator), com chave
   ``sentenca_id = <post_id>_<ordem>`` e ``post_id`` como chave estrangeira.
2. Selecao: entra a sentenca com algum **verbo-alvo** = verbo (VERB) da sentenca sem tripla na rede.
   Motivos: ``a`` nenhuma tripla extraida; ``b`` triplas extraidas, todas rejeitadas pelos filtros
   da rede; ``c`` ha tripla na rede, mas sobrou verbo sem tripla.
3. Recaptura, uma sentenca por chamada: sentenca + anterior + verbos-alvo + triplas do SVO nela -> so as
   relacoes que faltam. So entram triplas cujo verbo e um verbo-alvo da sentenca; os nos passam pela regra
   do projeto (``normalizar_no``).
4. Ajustes (``ajustar_captura``) e regras da rede; juiz PASS/FAIL (``julgar_llm``) nas triplas do SVO
   e, conforme ``juiz_na_recaptura`` e ``juiz_na_segunda_recaptura``, nas recapturadas; corretor nas reprovadas que
   tem conserto (``sem_conserto``, ``corrigir_reprovadas``), que so voltam ao juiz com ``conferir_corrigidas``.
   Orquestracao em ``pipeline_llm.py``.
"""
from __future__ import annotations

import re
from time import perf_counter

import pandas as pd

import avaliacao_svo as av
import llm_cliente as lc

CHAVE = ["post_id", "sujeito_no", "verbo", "objeto_no"]
ETAPAS = ("recaptura", "juiz", "corretor")   # um .md por etapa em configs/prompts/
SEM_JUIZ = "sem juiz"   # ``juiz_resposta`` da tripla que entrou sem passar pelo juiz


def _ler_prompt_md(texto: str) -> dict:
    """Le um prompt em Markdown (``configs/prompts/<etapa>.md``) e devolve o bloco ``versao``,
    ``instrucao``, ``entrada`` e ``exemplos``. Formato: front matter YAML com ``versao``;
    ``# Instrucao`` e ``# Entrada`` (texto livre); ``# Exemplos`` com um
    ``## Exemplo N`` por exemplo e um ``### campo`` por campo (``sentenca``, ``resposta``...)."""
    import re

    import yaml

    m = re.match(r"---\n(.*?)\n---\n", texto, re.S)
    bloco = dict(yaml.safe_load(m.group(1)))
    corpo = texto[m.end():]
    secoes = re.split(r"^# (\w+)[^\n]*\n", corpo, flags=re.M)[1:]
    for nome, conteudo in zip(secoes[0::2], secoes[1::2]):
        chave = nome.lower()
        if chave in ("instrucao", "entrada"):
            bloco[chave] = conteudo.strip("\n")
        elif chave == "exemplos":
            exemplos = []
            for ex in re.split(r"^## [^\n]*\n", conteudo, flags=re.M)[1:]:
                partes = re.split(r"^### (\w+)[^\n]*\n", ex, flags=re.M)[1:]
                exemplos.append({c: v.strip("\n") for c, v in zip(partes[0::2], partes[1::2])})
            bloco["exemplos"] = exemplos
    return bloco


def carregar_prompts(pasta) -> dict:
    """``{etapa: bloco}`` dos ``.md`` da pasta; cada bloco tem ``instrucao``, ``entrada``, ``exemplos``
    e ``versao``."""
    from pathlib import Path

    return {e: _ler_prompt_md((Path(pasta) / f"{e}.md").read_text(encoding="utf-8")) for e in ETAPAS}


def versao_dos_prompts(prompts: dict) -> str:
    """A versao comum das etapas ou ``recaptura=x;juiz=y;...`` quando diferem."""
    vs = {e: str(b.get("versao")) for e, b in prompts.items()}
    return next(iter(vs.values())) if len(set(vs.values())) == 1 else ";".join(f"{e}={v}" for e, v in vs.items())


AGENTE_IMPLICITO = "[agente implícito]"


def _sem_neg(v: str) -> str:
    return v.removeprefix("nao-")


def _sentenca_de_cada_tripla(sentencas_triplas: pd.Series, textos: list) -> pd.Series:
    """Indice da sentenca (de ``textos``) a que cada tripla pertence; -1 se nenhuma.

    Primeiro o texto igual (o segmentador e o mesmo do extrator). Se nao houver, a sentenca que contem
    a da tripla ou esta contida nela, com a maior sobreposicao.
    """
    import re

    norm = [re.sub(r"\s+", " ", x).strip() for x in textos]
    saida = []
    for s in sentencas_triplas:
        s = re.sub(r"\s+", " ", str(s)).strip()
        if s in norm:
            saida.append(norm.index(s))
            continue
        cands = [(min(len(s), len(x)), i) for i, x in enumerate(norm) if x and s and (x in s or s in x)]
        saida.append(max(cands)[1] if cands else -1)
    return pd.Series(saida, index=sentencas_triplas.index, dtype=int)


DETERMINANTES = {"o", "a", "os", "as", "um", "uma", "do", "da", "dos", "das", "no", "na", "nos", "nas",
                 "meu", "minha", "seu", "sua", "nosso", "nossa", "esse", "essa", "este", "esta", "pelo", "pela"}

CLASSES_DE_NOME = {"NOUN", "PROPN", "PRON", "NUM"}


def sentencas_do_corpus(posts: pd.DataFrame, triplas: pd.DataFrame, flags_rede: list, nlp,
                        nos_contados=(), verbos_com_tripla: bool = False,
                        formas_verbais: dict | None = None, verbos_fora=(), exige_nome: bool = False) -> pd.DataFrame:
    """Uma linha por sentenca de cada post, com o que o SVO extraiu dela e os verbos-alvo.

    A tripla e atribuida a sentenca pelo texto (``triplas.sentenca`` sai do mesmo segmentador).
    Colunas: ``sentenca_id``, ``post_id``, ``ordem``, ``texto``, ``texto_anterior``, ``n_triplas``,
    ``n_na_rede``, ``triplas_svo`` (todas), ``verbos_alvo`` (lemas), ``formas_alvo`` (como no texto),
    ``motivo`` (a, b, c ou vazio = nao entra).

    ``verbos_com_tripla``: os verbos que ja tem tripla na rede tambem viram alvo, para a
    LLM acrescentar o que o SVO perdeu deles (outro sujeito ou objeto coordenado); ``triplas_svo`` mostra o
    que ja existe. Sentenca em que todos os verbos ja tinham tripla recebe o motivo ``d``.

    ``formas_verbais`` (``{forma: lema}``, ``extracao_llm.formas_verbais``): forma verbal que o parser le como
    substantivo, nome proprio ou adjetivo ("desejo a voce", "VOCE CONHECE", "poder titular") vira alvo com o
    lema da lista, salvo logo depois de determinante ("o desejo do povo").

    Filtro da fila (``motivo`` vazio, a sentenca nao vai a LLM): ``exige_nome`` tira a que nao tem substantivo,
    nome proprio, pronome nem numeral; ``verbos_fora`` tira aquela cujos verbos-alvo estao todos na lista. A
    sentenca com outro verbo-alvo vai inteira, com todos os verbos.
    """
    import svo_utils as su

    t = triplas.copy()
    t["na_rede"] = av.na_visao_da_rede(t, flags_rede, nos_contados)
    formas = {str(k).lower(): v for k, v in (formas_verbais or {}).items()}

    def lema_alvo(tok, doc):
        """Lema do verbo-alvo, ou None: a forma listada ganha do parser, salvo depois de determinante."""
        if tok.lower_ in formas and not (tok.i > 0 and (doc[tok.i - 1].pos_ == "DET"
                                                         or doc[tok.i - 1].lower_ in DETERMINANTES)):
            return formas[tok.lower_]
        return su.lema_verbo(tok) if tok.pos_ == "VERB" else None

    linhas = []
    for p in posts.itertuples(index=False):
        doc = su.analisar(p.message, nlp)
        do_post = t[t["post_id"] == p.post_id]
        anterior = ""
        textos = [p.message[s.start_char:s.end_char].strip() for s in doc.sents]
        dono = _sentenca_de_cada_tripla(do_post["sentenca"], textos)
        for ordem, (sent, texto) in enumerate(zip(doc.sents, textos), 1):
            if not texto:
                continue
            nela = do_post[dono == ordem - 1]
            verbos_rede = {_sem_neg(v) for v in nela.loc[nela["na_rede"], "verbo"]}
            alvo = [(tok.text, lema) for tok in sent if (lema := lema_alvo(tok, doc))]
            sem_tripla = [(f, l) for f, l in alvo if l not in verbos_rede]
            if not verbos_com_tripla:
                alvo = sem_tripla
            if not alvo or {l for _, l in alvo} <= set(verbos_fora or ()):
                motivo = ""
            elif exige_nome and not any(tok.pos_ in CLASSES_DE_NOME for tok in sent):
                motivo = ""
            elif not sem_tripla:
                motivo = "d"
            elif nela.empty:
                motivo = "a"
            elif not nela["na_rede"].any():
                motivo = "b"
            else:
                motivo = "c"
            linhas.append({"sentenca_id": f"{p.post_id}_{ordem:03d}", "post_id": p.post_id, "ordem": ordem,
                           "texto": texto, "texto_anterior": anterior, "n_triplas": len(nela),
                           "n_na_rede": int(nela["na_rede"].sum()),
                           "triplas_svo": list(zip(nela["sujeito_no"], nela["verbo"], nela["objeto_no"])),
                           "verbos_alvo": sorted({l for _, l in alvo}),
                           "formas_alvo": list(dict.fromkeys(f for f, _ in alvo)), "motivo": motivo})
            anterior = texto
    return pd.DataFrame(linhas)


# ---------------------------------------------------------------- LLM: uma sentenca por chamada

def _responder(chat, lista_msgs: list, max_novos: int) -> list:
    """Uma chamada por item; em paralelo quando o backend tem ``mapear`` (``paralelo`` > 1 na OpenAI).
    A ordem das respostas e a dos itens, entao o processamento depois e o mesmo da versao sequencial."""
    mapear = getattr(chat, "mapear", None)
    if mapear is None:
        return [chat.chat(m, max_novos) for m in lista_msgs]
    return mapear(lambda m: chat.chat(m, max_novos), lista_msgs)


SEM_RESPOSTA = "SEM RESPOSTA"   # texto no lugar da resposta que o modelo nao deu
MAX_RECAPTURA = 200      # tokens da resposta da recaptura


def mensagens_da_recaptura(bloco: dict, fila: pd.DataFrame) -> list:
    """As mensagens da recaptura, uma lista por sentenca da fila."""
    return [lc.mensagens_do_bloco(bloco, lc.preencher(bloco["entrada"], {
        "contexto": s.texto_anterior or "(início do post)", "sentenca": s.texto,
        "verbos": ", ".join(s.formas_alvo), "ja_extraidas": lc.texto_triplas(s.triplas_svo),
        "reprovadas": getattr(s, "reprovadas", "NENHUMA") or "NENHUMA"})) for s in fila.itertuples(index=False)]


def recapturar_llm(chat, fila: pd.DataFrame, bloco: dict, nlp, modelo: str, max_novos: int = MAX_RECAPTURA) -> pd.DataFrame:
    """Uma chamada por sentenca da fila, em sequencia; so verbos-alvo; nos pela regra do projeto."""
    import svo_utils as su

    linhas = []
    itens = list(fila.itertuples(index=False))
    inicio = perf_counter()
    respostas = _responder(chat, mensagens_da_recaptura(bloco, fila), max_novos)
    ms = (perf_counter() - inicio) * 1000 / max(len(itens), 1)     # media por sentenca
    for s, resp in zip(itens, respostas):
        doc = su.analisar(s.texto, nlp)
        ja = set(s.triplas_svo)
        for suj, v, obj in ler_triplas_geradas(resp):
            verbo = normalizar_verbo(v, nlp)
            if _sem_neg(verbo) not in s.verbos_alvo:
                continue
            t = (normalizar_no(suj, doc, nlp), verbo, normalizar_no(obj, doc, nlp))
            if t in ja:
                continue
            ja.add(t)
            linhas.append({"sentenca_id": s.sentenca_id, "post_id": s.post_id, "motivo": s.motivo, "modelo": modelo,
                           "sujeito_no": t[0], "verbo": t[1], "objeto_no": t[2],
                           "sujeito_llm": suj, "verbo_llm": v, "objeto_llm": obj, "sentenca": s.texto,
                           "resposta": resp, "ms": ms})
    return pd.DataFrame(linhas, columns=["sentenca_id", "post_id", "motivo", "modelo", "sujeito_no", "verbo",
                                         "objeto_no", "sujeito_llm", "verbo_llm", "objeto_llm", "sentenca",
                                         "resposta", "ms"])


def fila_da_segunda_recaptura(sent: pd.DataFrame, todas: pd.DataFrame, verbos_fora=()) -> pd.DataFrame:
    """Sentencas da fila com verbo-alvo ainda sem tripla aprovada pelo juiz, para a 2a recaptura.

    Casa as triplas com a sentenca por ``post_id`` e texto. Em cada linha: ``verbos_alvo`` e ``formas_alvo`` so com
    os verbos descobertos (no infinitivo); ``triplas_svo`` com as aprovadas da sentenca (o LLM nao as repete);
    ``reprovadas`` com uma linha ``(s; v; o): motivo`` por tripla reprovada, ou ``NENHUMA``. A sentenca em que so
    faltam verbos de ``verbos_fora`` nao entra.
    """
    if sent.empty:
        return sent.assign(reprovadas=pd.Series(dtype=str))
    aprova = todas["juiz_aprova"].astype(bool)
    chave = list(zip(todas["post_id"], todas["sentenca"].fillna("").astype(str).str.strip()))
    linhas = []
    for s in sent[sent["motivo"] != ""].itertuples(index=False):
        nela = pd.Series([k == (s.post_id, str(s.texto).strip()) for k in chave], index=todas.index, dtype=bool)
        da = todas[nela]
        ok, ruim = da[aprova[nela]], da[~aprova[nela]]
        if "juiz_resposta" in ruim:      # sem veredito nao ha motivo a mostrar
            ruim = ruim[ruim["juiz_resposta"] != SEM_RESPOSTA]
        cobertos = {_sem_neg(v) for v in ok["verbo"]}
        falta = [v for v in s.verbos_alvo if v not in cobertos]
        if set(falta) <= set(verbos_fora or ()):  # vale tambem para nenhum verbo descoberto
            continue
        reprovadas = "\n".join(f"({r.sujeito_no}; {r.verbo}; {r.objeto_no}): {r.juiz_motivo}"
                                for r in ruim.itertuples(index=False)) or "NENHUMA"
        linhas.append({**s._asdict(), "verbos_alvo": falta, "formas_alvo": falta,
                       "triplas_svo": list(zip(ok["sujeito_no"], ok["verbo"], ok["objeto_no"])),
                       "reprovadas": reprovadas})
    return pd.DataFrame(linhas, columns=[*sent.columns, "reprovadas"])


def ler_veredito(texto: str) -> tuple[bool, str]:
    """``PASS`` -> (True, ""); ``FAIL: motivo`` -> (False, motivo); qualquer outra coisa conta como FAIL."""
    t = texto.strip()
    if t.upper().startswith("PASS"):
        return True, ""
    return False, t.split(":", 1)[1].strip() if ":" in t else t


def julgar_llm(chat, triplas: pd.DataFrame, bloco: dict, max_novos: int = 60) -> pd.DataFrame:
    """Juiz PASS/FAIL (``juiz.md``): uma tripla por chamada (em paralelo se o backend permitir)."""
    aprova, motivo, resposta = [], [], []
    msgs = [lc.mensagens_do_bloco(bloco, lc.preencher(bloco["entrada"], {
        k: ("" if pd.isna(v) else str(v)) for k, v in t.items()})) for t in triplas.to_dict("records")]
    for r in _responder(chat, msgs, max_novos):
        ok, m = ler_veredito(r)
        aprova.append(ok), motivo.append(m), resposta.append(r)
    return pd.DataFrame({"juiz_aprova": aprova, "juiz_motivo": motivo, "juiz_resposta": resposta}, index=triplas.index)


# ---------------------------------------------------------------- refletir e corrigir (Zheng et al., 2026)

def sem_conserto(motivos: pd.Series, padroes: list) -> pd.Series:
    """True para o motivo do juiz que casa com algum dos ``padroes`` (regex, sem diferenciar maiusculas): locucao,
    bordao, credito... Trocar sujeito ou objeto nao conserta a tripla, entao ela nao vai ao corretor."""
    regras = [re.compile(p, re.IGNORECASE) for p in padroes or ()]
    return motivos.fillna("").astype(str).map(lambda m: any(r.search(m) for r in regras)).astype(bool)


def corrigir_reprovadas(corretor, juiz, reprovadas: pd.DataFrame, bloco_corretor: dict, bloco_juiz: dict, nlp,
                        ja: set, rodadas: int = 2, no_longo: bool = False, nos_contados=(),
                        max_novos: int = 80, conferir: bool = True) -> pd.DataFrame:
    """A tripla que o juiz reprovou volta a LLM com o motivo; a corrigida passa de novo pelo juiz.

    Com ``conferir=False`` (``extracao_llm.conferir_corrigidas``) ha uma rodada so, e a corrigida que passa nas
    regras entra direto, com ``juiz_resposta`` igual a ``SEM_JUIZ``.

    Uma chamada do corretor por tripla e rodada (``corretor.md``: frase anterior, frase, tripla e motivo
    -> ``(sujeito; verbo; objeto)`` do MESMO verbo ou ``DESCARTAR``). A corrigida recebe a mesma
    normalizacao do no, os ajustes (``ajustar_captura``) e as regras da rede; e descartada se for igual a
    reprovada ou ja estiver em ``ja`` (chaves ``(post_id, sujeito_no, verbo, objeto_no)`` da rede final).
    Reprovada de novo, volta ao corretor com o novo motivo, ate ``rodadas``. Devolve uma linha por
    tentativa: ``rodada``, ``id_original``, a tripla original, a corrigida, ``acao``
    (corrigida/descartar/igual/duplicada/fora_das_regras/verbo_diferente) e o veredito do juiz.
    """
    pendentes = [{**t, "id_original": i, "motivo": t.get("juiz_motivo", "")}
                 for i, t in reprovadas.to_dict("index").items()]
    linhas = []
    for rodada in range(1, rodadas + 1):
        a_julgar, nesta = [], set()
        respostas = _responder(corretor, [_mensagens_do_corretor(bloco_corretor, t) for t in pendentes], max_novos)
        for t, resp in zip(pendentes, respostas):
            base = _tentativa(rodada, t, resp)
            geradas = ler_triplas_geradas(resp)
            if not geradas or resp.strip().upper().startswith("DESCARTAR"):
                linhas.append(base)
                continue
            n, nas_regras = _normalizar_corrigida(geradas[0], t["sentenca"], nlp, no_longo, nos_contados)
            base.update(sujeito_no=n["sujeito_no"], verbo=n["verbo"], objeto_no=n["objeto_no"])
            chave = (t["post_id"], n["sujeito_no"], n["verbo"], n["objeto_no"])
            base["acao"] = _acao_da_correcao(t, n, nas_regras, chave in ja or chave in nesta)
            if base["acao"] == "corrigida" and not conferir:
                ja.add(chave)
                base.update(juiz_aprova=True, juiz_resposta=SEM_JUIZ)
            elif base["acao"] == "corrigida":
                nesta.add(chave)
                a_julgar.append((base, t, chave))   # o juiz completa juiz_aprova/juiz_motivo da mesma linha
            linhas.append(base)
        pendentes = _julgar_corrigidas(juiz, a_julgar, bloco_juiz, ja)
        if not pendentes:
            break
    return pd.DataFrame(linhas)


def _mensagens_do_corretor(bloco_corretor: dict, t: dict) -> list:
    return lc.mensagens_do_bloco(bloco_corretor, lc.preencher(bloco_corretor["entrada"], {
        "contexto": t.get("contexto") or "(início do post)", "sentenca": t["sentenca"],
        "sujeito_no": t["sujeito_no"], "verbo": t["verbo"], "objeto_no": t["objeto_no"],
        "motivo": t["motivo"] or "(sem justificativa)"}))


def _tentativa(rodada: int, t: dict, resp: str) -> dict:
    """Linha de uma tentativa do corretor; ate ser lida, a resposta conta como ``descartar``."""
    return {"rodada": rodada, "id_original": t["id_original"], "post_id": t["post_id"],
            "sentenca": t["sentenca"], "origem": t.get("origem", ""), "contexto": t.get("contexto", ""),
            "sujeito_antes": t["sujeito_no"], "verbo_antes": t["verbo"], "objeto_antes": t["objeto_no"],
            "motivo_antes": t["motivo"], "resposta_corretor": resp,
            "sujeito_no": "", "verbo": "", "objeto_no": "", "acao": "descartar",
            "juiz_aprova": False, "juiz_motivo": "", "juiz_resposta": ""}


def _normalizar_corrigida(gerada: tuple, sentenca: str, nlp, no_longo: bool, nos_contados) -> tuple:
    """A tripla do corretor com a normalizacao do no e os ajustes; diz tambem se passa nas regras da rede."""
    import svo_utils as su

    suj, v, obj = gerada
    doc = su.analisar(sentenca, nlp)
    nova = pd.DataFrame([{"sujeito_no": normalizar_no(suj, doc, nlp), "verbo": normalizar_verbo(v, nlp),
                          "objeto_no": normalizar_no(obj, doc, nlp), "sujeito_llm": suj, "objeto_llm": obj,
                          "sentenca": sentenca}])
    nova, fica = ajustar_captura(nova, nlp, no_longo=no_longo)
    nas_regras = bool(fica.iloc[0]) and bool(regras_da_rede(nova, nos_contados).iloc[0])
    return nova.iloc[0], nas_regras


def _acao_da_correcao(original: dict, nova, nas_regras: bool, repetida: bool) -> str:
    """O que vale a tripla corrigida; so a ``corrigida`` volta ao juiz."""
    if _sem_neg(nova["verbo"]) != _sem_neg(original["verbo"]):
        return "verbo_diferente"
    if (nova["sujeito_no"], nova["objeto_no"]) == (original["sujeito_no"], original["objeto_no"]):
        return "igual"
    if not nas_regras:
        return "fora_das_regras"
    if repetida:
        return "duplicada"
    return "corrigida"


def _julgar_corrigidas(juiz, a_julgar: list, bloco_juiz: dict, ja: set) -> list:
    """As corrigidas da rodada vao juntas ao juiz (em paralelo se o backend permitir).

    A aprovada entra em ``ja``; a reprovada volta como pendente da proxima rodada, com o novo motivo."""
    if not a_julgar:
        return []
    proximas = []
    vereditos = julgar_llm(juiz, pd.DataFrame([{**b} for b, _, _ in a_julgar]), bloco_juiz)
    for (base, t, chave), (_, v) in zip(a_julgar, vereditos.iterrows()):
        base.update(juiz_aprova=bool(v["juiz_aprova"]), juiz_motivo=v["juiz_motivo"])
        if base["juiz_aprova"]:
            ja.add(chave)
        else:
            proximas.append({**t, "sujeito_no": base["sujeito_no"], "verbo": base["verbo"],
                             "objeto_no": base["objeto_no"], "motivo": v["juiz_motivo"]})
    return proximas


# ---------------------------------------------------------------- regras de ajuste da captura
# Camada da extracao LLM aplicada as triplas do extrator E da recaptura antes do juiz. Nao muda as
# regras de extracao do svo_utils.

PRONOMES_AJUSTE = {"te": "você", "ti": "você", "tu": "você", "contigo": "você", "me": "eu", "mim": "eu",
                   "comigo": "eu", "nos": "nós", "conosco": "nós"}
PALAVRAS_NO_LONGO = 4
# A7: "a gente" pronome (1a pessoa do plural) -> nos, como no gold; "minha gente", "nossa gente" e "de gente"
# (vocativo, pessoas) ficam.
GENTE_PRONOME = {"a gente", "da gente", "pra gente", "para a gente", "para gente", "com a gente", "na gente"}
GENTE_PRONOME_RE = re.compile(r"\b(?:a|da|pra|para|na) gente\b", re.IGNORECASE)


def _infinitivo_do_participio(verbo: str, vocab) -> str:
    """'firmado' -> 'firmar' (A3): so troca quando o lema ja nao e infinitivo e um unico candidato
    (-ar/-er/-ir) tem vetor no vocabulario do lg."""
    neg = verbo.startswith("nao-")
    base = verbo.removeprefix("nao-")
    if base.endswith(("ar", "er", "ir", "or", "ôr")):
        return verbo
    for suf in ("ados", "adas", "idos", "idas", "ado", "ada", "ido", "ida"):
        if base.endswith(suf):
            raiz = base[: -len(suf)]
            cands = [raiz + "ar"] if suf.startswith("a") else [raiz + "er", raiz + "ir"]
            cands = [c for c in cands if vocab is None or vocab.has_vector(c)]
            if len(cands) == 1:
                return f"nao-{cands[0]}" if neg else cands[0]
            return verbo
    return verbo


def _ajustar_no(no: str, nlp, no_longo: bool = False) -> str:
    import re

    n = no.strip()
    if n in PRONOMES_AJUSTE:                                     # A1
        return PRONOMES_AJUSTE[n]
    if no_longo and (":" in n or len(n.split()) > PALAVRAS_NO_LONGO):   # A4 (extracao_llm.ajuste_no_longo)
        n = n.split(":")[0].strip()
        if len(n.split()) > PALAVRAS_NO_LONGO or n == no.strip():
            primeiro = n.split()[0]
            n = nlp(primeiro)[0].lemma_.lower() if nlp is not None else primeiro
    return n


VALOR_RE = re.compile(r"r\$\s*[\d.,]+\s*(milh(?:ão|ões|ao|oes)|bilh(?:ão|ões|ao|oes)|mil)?\b", re.IGNORECASE)
ESCALA = {"mil": "mil", "milhão": "milhão", "milhões": "milhão", "milhao": "milhão", "milhoes": "milhão",
          "bilhão": "bilhão", "bilhões": "bilhão", "bilhao": "bilhão", "bilhoes": "bilhão"}


def _no_do_valor(no: str, sintagma: str = "", sentenca: str = "") -> str:
    """A5: no de valor em reais ('r$' ou 'r$39,5') vira a escala ('R$ 10 milhões' -> milhão), procurada no
    sintagma e, sem ele, na sentenca se ela tem um valor so; sem escala, fica 'r$'."""
    n = no.strip().lower()
    if not (n == "r$" or re.fullmatch(r"r\$\s*[\d.,]+", n)):
        return no
    for texto in (sintagma, sentenca):
        valores = VALOR_RE.findall(str(texto or ""))
        if len(valores) == 1:
            return ESCALA.get(valores[0].lower(), "r$")
        if valores:
            return "r$"                                   # dois valores: nao adivinha qual
    return "r$"


def _objeto_e_verbo(objeto_no: str, sentenca: str, nlp, _docs={}) -> bool:
    """A8: o objeto e um verbo da sentenca ('Pernambuco merece crescer' -> crescer)? Substantivo terminado em
    -ar/-er/-ir ('lugar', 'jantar') so cai se o parser o marcou como verbo nesta sentenca."""
    if nlp is None or not sentenca or " " in str(objeto_no).strip():
        return False
    if sentenca not in _docs:
        _docs[sentenca] = nlp(sentenca)
    o = str(objeto_no).strip().lower()
    return any(tok.pos_ == "VERB" and o in (tok.lower_, tok.lemma_.lower()) for tok in _docs[sentenca])


def _gente_pronome(no: str, sintagma: str, sentenca: str) -> bool:
    """A7: o no 'gente' vem do pronome "a gente"? Decide pelo sintagma (extrator: 'a gente'; LLM: as vezes so
    'gente') e, sem sintagma decisivo, pela sentenca."""
    if no != "gente":
        return False
    s = str(sintagma or "").strip().lower()
    if s in GENTE_PRONOME:
        return True
    if s not in ("", "gente"):
        return False
    return bool(GENTE_PRONOME_RE.search(str(sentenca or "")))


def ajustar_captura(triplas: pd.DataFrame, nlp=None, no_longo: bool = False) -> tuple[pd.DataFrame, pd.Series]:
    """Aplica as regras de ajuste A1-A8 e devolve (triplas ajustadas, mascara das que ficam).

    A4 (``no_longo``) e opcional na funcao e ligada no fluxo (``extracao_llm.ajuste_no_longo``): no de
    "tipo + nome proprio" vira o nucleo.

    A1 pronome oblíquo/tônico -> eu/você/nós; A2 descarta autolaço (sujeito = objeto); A3 particípio
    como verbo -> infinitivo; A4 nó com mais de 4 palavras ou ':' -> núcleo; A5 valor em reais -> a escala
    ('R$ 10 milhões' -> 'milhão'; sem escala, 'r$'); A6 descarta 'se' como sujeito ou objeto; A7 'gente' do
    pronome "a gente" -> 'nós'; A8 descarta objeto que é verbo na sentença ('merece crescer'). O sintagma (A5,
    A7) vem de ``sujeito``/``objeto`` no extrator ou ``sujeito_llm``/``objeto_llm`` na recaptura; sem ele, da
    ``sentenca``.
    """
    if triplas.empty:
        return triplas.copy(), pd.Series(dtype=bool)
    t = triplas.copy()
    vazio = pd.Series("", index=t.index)
    sentenca = t["sentenca"] if "sentenca" in t else vazio
    sintagmas = {}
    for lado in ("sujeito", "objeto"):
        llm = t[f"{lado}_llm"].fillna("") if f"{lado}_llm" in t else vazio
        sintagma = t[lado].fillna("").where(t[lado].fillna("").astype(str).str.strip() != "", llm) if lado in t else llm
        sintagmas[lado] = sintagma
        a7 = [_gente_pronome(n, s, f) for n, s, f in zip(t[f"{lado}_no"], sintagma, sentenca)]
        t.loc[a7, f"{lado}_no"] = "nós"
    vocab = nlp.vocab if nlp is not None else None
    t["sujeito_no"] = [s if s == "[agente implícito]" else _ajustar_no(s, nlp, no_longo) for s in t["sujeito_no"]]
    t["objeto_no"] = [_no_do_valor(_ajustar_no(o, nlp, no_longo), s, f)
                      for o, s, f in zip(t["objeto_no"], sintagmas["objeto"], sentenca)]
    t["verbo"] = [_infinitivo_do_participio(v, vocab) for v in t["verbo"]]
    a8 = pd.Series([_objeto_e_verbo(o, f, nlp) for o, f in zip(t["objeto_no"], sentenca)], index=t.index)
    fica = (t["sujeito_no"] != t["objeto_no"]) & ~t["sujeito_no"].eq("se") & ~t["objeto_no"].eq("se") & ~a8
    return t, fica


def regras_da_rede(triplas: pd.DataFrame, nos_contados=()) -> pd.Series:
    """True para a tripla recapturada que SOBREVIVE as mesmas regras de no da rede do extrator.

    Aplica as flags de ``avaliacao.flags_da_rede`` que dependem so da tripla: no generico
    (``svo_utils.no_generico``: que, quem, isso, o, bora, simbora) no sujeito ou no objeto e locucao
    verbal (``svo_utils.locucao_verbal``). As flags estruturais (fallback, sujeitos/objetos multiplos)
    vem da arvore do parser e nao existem numa tripla escrita pelo LLM. ``nos_contados``
    (``quem``) sao nos genericos que a avaliacao conta (``avaliacao_svo.na_visao_da_rede``).
    """
    import svo_utils as su

    if triplas.empty:
        return pd.Series(dtype=bool)
    contados = set(nos_contados or ())

    def generico(no):
        return su.no_generico(no) and no not in contados

    return pd.Series([not (generico(s) or generico(o) or su.locucao_verbal(v, o))
                      for s, v, o in zip(triplas["sujeito_no"], triplas["verbo"], triplas["objeto_no"])],
                     index=triplas.index)


# ---------------------------------------------------------------- leitura e normalizacao da resposta do LLM

def ler_triplas_geradas(texto: str) -> list[tuple[str, str, str]]:
    """Linhas ``(sujeito; verbo; objeto)`` da resposta; 'NENHUMA' ou linha mal formada e ignorada."""
    saida = []
    for linha in texto.splitlines():
        linha = linha.strip().lstrip("-*•0123456789. ").strip().rstrip(".;").strip()
        if linha.startswith("(") and linha.endswith(")"):
            linha = linha[1:-1]
        partes = [p.strip().strip("\"'").strip() for p in linha.split(";")]
        partes = [p for p in partes if p] if len(partes) > 3 else partes
        if len(partes) == 3 and all(partes) and tuple(partes) not in saida:
            saida.append(tuple(partes))
    return saida


PRONOMES_NO = {"eu": "eu", "nós": "nós", "nos": "nós", "você": "você", "vocês": "vocês", "a gente": "gente",
               "[agente implícito]": "[agente implícito]", "agente implícito": "[agente implícito]"}


def normalizar_verbo(texto: str, nlp) -> str:
    """Infinitivo em minuscula; 'não X' / 'nao-x' viram 'nao-<lema>'."""
    v = texto.strip().lower()
    negado = v.startswith(("nao-", "não-", "não ", "nao "))
    if negado:
        v = v.split("-", 1)[1] if v[3] == "-" else v.split(" ", 1)[1]
    v = v.split()[0] if v else v
    if not v.endswith(("ar", "er", "ir", "or", "ôr")):
        v = nlp(v)[0].lemma_.lower()
    return f"nao-{v}" if negado else v


def normalizar_no(texto: str, doc, nlp) -> str:
    """No da regra do projeto (``svo_utils.no_da_entidade``) para um sintagma escrito pelo LLM.

    Procura no doc do post o token do nucleo do sintagma (primeiro NOUN/PROPN/NUM do sintagma
    analisado; senao a raiz) e aplica a mesma regra do extrator; se o token nao estiver no post,
    usa o lema do nucleo.
    """
    import svo_utils as su

    t = texto.strip().strip("\"'").lower()
    if t in PRONOMES_NO:
        return PRONOMES_NO[t]
    if t.startswith("@"):
        return t.split()[0]
    frase = nlp(t)
    # substantivo primeiro ("11 leitos" -> leito; "R$ 10 milhões" -> milhão); numeral so sem substantivo
    nucleos = ([x for x in frase if x.pos_ in ("NOUN", "PROPN")] or [x for x in frase if x.pos_ in ("NUM", "SYM")]
               or [x for x in frase if x.dep_ == "ROOT"])
    if not nucleos:
        return t
    alvo = nucleos[0]
    for tok in doc:
        if tok.lower_ == alvo.lower_:
            return su.no_da_entidade(tok, doc)
    return alvo.lemma_.lower()


# ---------------------------------------------------------------- saida no formato da rede (notebook 03)

COLUNAS_TRIPLETS = ["post_id", "governador", "uf", "data", "ano_mes",
                    "sujeito", "sujeito_no", "sujeito_rede", "verbo", "verbo_negado", "objeto", "objeto_no",
                    "objeto_rede", "objeto_valor", "objeto_finalidade", "objeto_tipo_ordem", "ner_sujeito", "ner_objeto",
                    "negacao", "voz_passiva", "objeto_via_fallback", "objeto_regido", "sujeitos_multiplos",
                    "objetos_multiplos", "sujeito_oculto", "sujeito_herdado", "no_generico_sujeito", "no_generico_objeto",
                    "locucao_verbal", "no_temporal_sujeito", "no_temporal_objeto", "no_nao_entidade_sujeito",
                    "no_nao_entidade_objeto", "sentenca", "origem"]
_FLAGS_DA_ARVORE = ["voz_passiva", "objeto_via_fallback", "objeto_regido", "sujeitos_multiplos", "objetos_multiplos",
                    "sujeito_oculto", "sujeito_herdado"]


METADADOS_POST = ["governador", "uf", "data", "ano_mes"]


def completar_metadados(triplas: pd.DataFrame, posts: pd.DataFrame) -> pd.DataFrame:
    """Copia das triplas com os metadados do post (``METADADOS_POST``) onde estao vazios.

    As triplas escritas pelo LLM (recaptura, correcao) nascem so com o ``post_id``. Coluna que ``posts`` nao
    tem (gabarito) fica como esta, e valor ja preenchido nao muda.
    """
    t = triplas.copy()
    meta = posts.drop_duplicates("post_id").set_index("post_id")
    for c in METADADOS_POST:
        if c in meta:
            do_post = t["post_id"].map(meta[c])
            t[c] = t[c].where(t[c].fillna("").astype(str) != "", do_post) if c in t else do_post
    return t


def triplas_para_rede(final: pd.DataFrame, posts: pd.DataFrame, aliases_persona: dict | None = None,
                      unificar_persona: bool = True) -> pd.DataFrame:
    """Triplas aprovadas pelo fluxo -> mesmo formato do ``triplets.csv`` do notebook 01, para a rede.

    ``verbo`` vira o lema sem negacao e ``verbo_negado`` guarda o ``nao-``. As flags que vem da arvore do parser
    (passiva, fallback, sujeito oculto...) sao as do extrator e ficam ``False`` nas triplas escritas pelo LLM; as
    que dependem so do no (generico, locucao, temporal, nao-entidade) sao recalculadas em todas, porque os ajustes
    mudam os nos. ``sujeito_rede``/``objeto_rede`` usam a persona do governador do post (``svo_utils.no_da_rede``).
    ``posts`` traz ``post_id`` e ``governador`` (e ``uf``, ``data``, ``ano_mes`` se houver).
    """
    import svo_utils as su

    aliases_persona = aliases_persona or {}
    t = final.reset_index(drop=True).copy()
    meta = posts.drop_duplicates("post_id").set_index("post_id")
    for c in METADADOS_POST:
        t[c] = t["post_id"].map(meta[c]) if c in meta else ""
    t["verbo_negado"] = t["verbo"].astype(str)
    t["verbo"] = t["verbo_negado"].str.removeprefix("nao-")
    t["negacao"] = t["verbo_negado"].str.startswith("nao-")
    for lado, llm in (("sujeito", "sujeito_llm"), ("objeto", "objeto_llm")):
        sintagma = t[lado] if lado in t else pd.Series("", index=t.index)
        if llm in t:
            sintagma = sintagma.where(sintagma.fillna("").astype(str) != "", t[llm])
        t[lado] = sintagma.fillna("").astype(str).where(lambda s: s != "", t[f"{lado}_no"])
    for c in _FLAGS_DA_ARVORE:
        t[c] = t[c].astype(str).eq("True") if c in t else False
    for lado in ("sujeito", "objeto"):
        t[f"no_generico_{lado}"] = t[f"{lado}_no"].map(su.no_generico)
        t[f"no_temporal_{lado}"] = t[f"{lado}_no"].map(su.no_temporal)
        t[f"no_nao_entidade_{lado}"] = t[f"{lado}_no"].map(su.no_nao_entidade)
        t[f"{lado}_rede"] = ([su.no_da_rede(n, s, g, aliases_persona.get(g, []))
                              for n, s, g in zip(t[f"{lado}_no"], t[lado], t["governador"])]
                             if unificar_persona else t[f"{lado}_no"])
    t["locucao_verbal"] = [su.locucao_verbal(v, o) for v, o in zip(t["verbo_negado"], t["objeto_no"])]
    for c in COLUNAS_TRIPLETS:
        if c not in t:
            t[c] = ""
    return t[COLUNAS_TRIPLETS]
