"""Aritmetica de avaliacao da extracao SVO -- precisao/recall/F1.

O julgamento (essa tripla esta certa? essa e uma tripla gold?) vem de anotacao e julgamento
externos. Este modulo so formaliza o calculo sobre julgamentos ja feitos.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


def recall_precisao_f1(n_gold: int, n_extraidas: int, n_match: int) -> dict:
    """Recall/precisao/F1 a partir de contagens ja decididas por julgamento
    linguistico (n_match = triplas extraidas com correspondente no gabarito
    gold). Nao decide o que e match -- exige comparacao semantica."""
    recall = n_match / n_gold if n_gold else float("nan")
    precisao = n_match / n_extraidas if n_extraidas else float("nan")
    soma = precisao + recall
    f1 = 2 * precisao * recall / soma if soma and not math.isnan(soma) else float("nan")
    return {
        "recall": round(100 * recall, 1),
        "precisao": round(100 * precisao, 1),
        "f1": round(100 * f1, 1),
    }


CAMPOS_TRIPLA = ("sujeito_no", "verbo", "objeto_no")
_CAMPO_EQUIV = {"sujeito_no": "sujeito", "verbo": "verbo", "objeto_no": "objeto"}
COLUNAS_DETALHE = ["post_id", "gold_sujeito", "gold_verbo", "gold_objeto",
                   "extraida_sujeito", "extraida_verbo", "extraida_objeto",
                   "match_estrito", "match_generoso"]


def _equivale(campo: str, extraida: str, gold: str, equivalencias: list, criterios: tuple, post_id: str) -> bool:
    if extraida == gold:
        return True
    for eq in equivalencias:
        if eq["campo"] != _CAMPO_EQUIV[campo] or eq["criterio"] not in criterios:
            continue
        if "post_id" in eq and str(eq["post_id"]) != str(post_id):
            continue
        golds = eq["gold"] if isinstance(eq["gold"], list) else [eq["gold"]]
        if eq["extraida"] == extraida and gold in golds:
            return True
    return False


def casar_triplas(gold: pd.DataFrame, extraidas: pd.DataFrame, equivalencias: list) -> pd.DataFrame:
    """Pareia, por post, triplas (sujeito_no, verbo, objeto_no) gold x extraidas,
    um-para-um, em tres passadas: igualdade exata, equivalencias 'estrito',
    equivalencias 'generoso'. Uma linha por gold (com a extraida pareada, ou
    vazia) e uma por extraida sem par -- nunca desalinha, porque o par e
    decidido aqui e gravado na mesma linha."""
    linhas = []
    for pid in sorted(set(gold["post_id"]) | set(extraidas["post_id"])):
        G = [tuple(r) for r in gold.loc[gold["post_id"] == pid, list(CAMPOS_TRIPLA)].itertuples(index=False)]
        E = [tuple(r) for r in extraidas.loc[extraidas["post_id"] == pid, list(CAMPOS_TRIPLA)].itertuples(index=False)]
        par, livres = {}, list(range(len(E)))
        for criterios, estrito in ((None, True), (("estrito",), True), (("estrito", "generoso"), False)):
            for gi, g in enumerate(G):
                if gi in par:
                    continue
                for ei in livres:
                    e = E[ei]
                    ok = e == g if criterios is None else all(
                        _equivale(c, e[k], g[k], equivalencias, criterios, pid) for k, c in enumerate(CAMPOS_TRIPLA))
                    if ok:
                        par[gi] = (ei, estrito)
                        livres.remove(ei)
                        break
        for gi, g in enumerate(G):
            ei, estrito = par.get(gi, (None, False))
            e = E[ei] if ei is not None else ("", "", "")
            linhas.append([pid, *g, *e, ei is not None and estrito, ei is not None])
        for ei in livres:
            linhas.append([pid, "", "", "", *E[ei], False, False])
    return pd.DataFrame(linhas, columns=COLUNAS_DETALHE)


def resumo_avaliacao(detalhe: pd.DataFrame) -> pd.DataFrame:
    """Recall/precisao/F1 nos criterios estrito e generoso a partir do detalhe."""
    # fillna("") em vez de comparar direto com "": o `_detalhe.csv` salvo por
    # este modulo pode ser recarregado do disco, e um `pd.read_csv` padrao
    # converte a celula vazia (sentinela de "sem par") em NaN, nao em "".
    n_gold = int((detalhe["gold_verbo"].fillna("") != "").sum())
    n_extraidas = int((detalhe["extraida_verbo"].fillna("") != "").sum())
    linhas = []
    for criterio in ("estrito", "generoso"):
        n_match = int(detalhe[f"match_{criterio}"].sum())
        linhas.append({"criterio": criterio, "n_gold": n_gold, "n_extraidas": n_extraidas, "n_match": n_match,
                       **recall_precisao_f1(n_gold, n_extraidas, n_match)})
    return pd.DataFrame(linhas)


def na_visao_da_rede(extraidas: pd.DataFrame, flags: list, nos_contados=()) -> pd.Series:
    """True para a tripla que sobrevive aos filtros padrão da rede (nenhuma flag de risco em ``True``).

    ``nos_contados`` (``avaliacao.nos_genericos_contados``; padrão: ``quem``): nó
    genérico que a AVALIAÇÃO conta. A flag ``no_generico_sujeito``/``no_generico_objeto`` deixa de
    excluir quando o nó daquele lado está na lista; as demais flags continuam valendo. A rede final
    (``grafo.excluir_no_generico``) não muda.
    """
    presentes = [f for f in flags if f in extraidas.columns]
    if not presentes:
        return pd.Series(True, index=extraidas.index)
    marcadas = extraidas[presentes].astype(str).eq("True")
    contados = set(nos_contados or ())
    for flag, col in (("no_generico_sujeito", "sujeito_no"), ("no_generico_objeto", "objeto_no")):
        if contados and flag in marcadas and col in extraidas:
            marcadas[flag] &= ~extraidas[col].isin(contados)
    return ~marcadas.any(axis=1)


def visao_da_rede(extraidas: pd.DataFrame, flags: list, nos_contados=()) -> pd.DataFrame:
    """Triplas que sobrevivem aos filtros padrão da rede (flags de risco em ``True``).

    A rede descarta fallback, duplicidade e nó genérico por padrão
    (``grafo.excluir_*``); medir só a visão "tudo" subestima a precisão do que a
    pesquisa de fato usa. Flags ausentes na tabela são ignoradas. ``nos_contados``:
    ver ``na_visao_da_rede``.
    """
    return extraidas[na_visao_da_rede(extraidas, flags, nos_contados)].copy()


# --- Causas de erro: categorias fechadas -------------------------------------------------------
REGENCIA_GOLD = frozenset({"participar", "contar", "chegar", "precisar", "torcer", "acreditar", "cuidar",
                           "agradecer", "investir", "tratar", "depender", "lutar", "despedir", "concorrer",
                           "entender", "ingressar", "desfrutar", "sonhar", "votar", "cumprir", "gostar"})
SUJEITOS_GENERICOS_GOLD = frozenset({"quem", "isso", "ele", "ela", "eles", "elas", "todo", "um", "pouco", "o"})
_FLAGS_FP = [("objeto_via_fallback", "fallback_objeto"), ("sujeitos_multiplos", "duplicidade"),
             ("objetos_multiplos", "duplicidade"), ("no_generico_sujeito", "no_generico"),
             ("no_generico_objeto", "no_generico"), ("voz_passiva", "passiva"),
             ("sujeito_herdado", "sujeito_herdado"), ("sujeito_oculto", "sujeito_oculto")]


def classificar_erro(detalhe: pd.DataFrame, extraidas: pd.DataFrame, criterio: str = "generoso") -> pd.DataFrame:
    """Lista cada falso negativo e falso positivo com uma categoria fechada de causa provável.

    Falso negativo (gold sem par): `agente_implicito`, `regencia`, `ter`, `sujeito_generico`,
    `no_diferente` (o verbo foi extraído no post, mas com outros nós) ou `verbo_nao_extraido`.
    Falso positivo (extraída sem par): pela primeira flag presente (`fallback_objeto`, `duplicidade`,
    `no_generico`, `passiva`, `sujeito_herdado`, `sujeito_oculto`) ou `sem_flag` (inclui os casos em que
    o gold está incompleto; só julgamento humano separa os dois).
    """
    casou = detalhe[f"match_{criterio}"].astype(bool)
    fn = detalhe[(detalhe["gold_verbo"].fillna("") != "") & ~casou]
    fp = detalhe[(detalhe["extraida_verbo"].fillna("") != "") & ~casou]
    ext = extraidas.copy()
    ext["post_id"] = ext["post_id"].astype(str)
    linhas = []
    for r in fn.itertuples(index=False):
        verbo = str(r.gold_verbo).removeprefix("nao-")
        mesmo_verbo = ext[(ext["post_id"] == str(r.post_id)) & (ext["verbo"].astype(str).str.removeprefix("nao-") == verbo)]
        if r.gold_sujeito == "[agente implícito]":
            cat = "agente_implicito"
        elif verbo in REGENCIA_GOLD:
            cat = "regencia"
        elif verbo == "ter":
            cat = "ter"
        elif r.gold_sujeito in SUJEITOS_GENERICOS_GOLD:
            cat = "sujeito_generico"
        elif len(mesmo_verbo):
            cat = "no_diferente"
        else:
            cat = "verbo_nao_extraido"
        linhas.append({"tipo_erro": "falso_negativo", "categoria": cat, "post_id": r.post_id,
                       "sujeito": r.gold_sujeito, "verbo": r.gold_verbo, "objeto": r.gold_objeto})
    for r in fp.itertuples(index=False):
        achada = ext[(ext["post_id"] == str(r.post_id)) & (ext["sujeito_no"] == r.extraida_sujeito)
                     & (ext["verbo"] == r.extraida_verbo) & (ext["objeto_no"] == r.extraida_objeto)]
        cat = "sem_flag"
        if len(achada):
            linha = achada.iloc[0]
            for flag, nome in _FLAGS_FP:
                if flag in achada.columns and str(linha[flag]) == "True":
                    cat = nome
                    break
        linhas.append({"tipo_erro": "falso_positivo", "categoria": cat, "post_id": r.post_id,
                       "sujeito": r.extraida_sujeito, "verbo": r.extraida_verbo, "objeto": r.extraida_objeto})
    return pd.DataFrame(linhas, columns=["tipo_erro", "categoria", "post_id", "sujeito", "verbo", "objeto"])


# --- Comparação de versões (unidade = post) ------------------------------------------------------
def rotular_extraidas(gold: pd.DataFrame, extraidas: pd.DataFrame, equivalencias: list,
                      criterio: str = "generoso") -> pd.Series:
    """``True`` para cada tripla extraida que o pareamento casou com uma gold.

    ``casar_triplas`` pareia por (post, sujeito_no, verbo, objeto_no), um-para-um;
    triplas identicas no mesmo post recebem os pares na ordem em que aparecem.
    """
    from collections import Counter

    det = casar_triplas(gold, extraidas, equivalencias)
    casadas = Counter(
        (r.post_id, r.extraida_sujeito, r.extraida_verbo, r.extraida_objeto)
        for r in det[det[f"match_{criterio}"]].itertuples(index=False))
    rotulo = []
    for r in extraidas[["post_id", "sujeito_no", "verbo", "objeto_no"]].itertuples(index=False):
        chave = tuple(r)
        rotulo.append(casadas[chave] > 0)
        if casadas[chave] > 0:
            casadas[chave] -= 1
    return pd.Series(rotulo, index=extraidas.index, name="correta")


def comparar_versoes(detalhe_a: pd.DataFrame, detalhe_b: pd.DataFrame, criterio: str = "generoso",
                     n_boot: int = 2000, seed: int = 0) -> dict:
    """Compara duas versões do extrator nos MESMOS posts (bootstrap pareado por post).

    Reamostra os posts uma vez e calcula o F1 das duas versões na mesma reamostragem; a diferença
    B - A herda a correlação entre as versões (por isso exige bem menos posts que um teste
    independente). Devolve diferença de F1 (pontos), IC 95% e p bilateral (2 x a menor cauda).
    """

    def tabela(det):
        d = det.assign(
            _g=(det["gold_verbo"].fillna("") != "").astype(int),
            _e=(det["extraida_verbo"].fillna("") != "").astype(int),
            _m=det[f"match_{criterio}"].astype(int),
        )
        return d.groupby("post_id")[["_g", "_e", "_m"]].sum()

    ta, tb = tabela(detalhe_a), tabela(detalhe_b)
    posts = ta.index.union(tb.index)
    a = ta.reindex(posts).fillna(0).to_numpy()
    b = tb.reindex(posts).fillna(0).to_numpy()

    def f1(x):
        g, e, m = x.sum(axis=0)
        return 2 * m / (g + e) if (g + e) else 0.0

    rng = np.random.default_rng(seed)
    difs = []
    for _ in range(n_boot):
        idx = rng.integers(0, len(posts), len(posts))
        difs.append(f1(b[idx]) - f1(a[idx]))
    difs = np.array(difs)
    obs = f1(b) - f1(a)
    inf, sup = np.percentile(difs, [2.5, 97.5])
    p = 1.0 if obs == 0 else float(min(1.0, 2 * min((difs <= 0).mean(), (difs >= 0).mean())))
    return {"dif_f1": round(100 * obs, 2), "ic_inf": round(100 * float(inf), 2), "ic_sup": round(100 * float(sup), 2),
            "p_bilateral": p, "n_posts": len(posts)}


def intervalo_f1_por_post(detalhe: pd.DataFrame, criterio: str = "generoso",
                          n_boot: int = 2000, seed: int = 0) -> dict:
    """Intervalo de 95% do F1 por reamostragem de posts (bootstrap percentil).

    O post é a unidade de amostragem: relações do mesmo post não são independentes.
    Com dezenas de posts o intervalo é largo; ele diz se uma diferença de poucos matches é
    sinal ou ruído.
    """

    d = detalhe.assign(
        _g=(detalhe["gold_verbo"].fillna("") != "").astype(int),
        _e=(detalhe["extraida_verbo"].fillna("") != "").astype(int),
        _m=detalhe[f"match_{criterio}"].astype(int),
    )
    por_post = d.groupby("post_id")[["_g", "_e", "_m"]].sum().to_numpy()
    rng = np.random.default_rng(seed)
    f1s = []
    for _ in range(n_boot):
        g, e, m = por_post[rng.integers(0, len(por_post), len(por_post))].sum(axis=0)
        r = m / g if g else 0.0
        p = m / e if e else 0.0
        f1s.append(2 * p * r / (p + r) if (p + r) else 0.0)
    inf, sup = np.percentile(f1s, [2.5, 97.5])
    return {"f1_ic_inf": round(100 * float(inf), 1), "f1_ic_sup": round(100 * float(sup), 1)}
