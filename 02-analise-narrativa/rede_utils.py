"""Seleção testável dos nós e das triplas usadas na rede narrativa."""
from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Mapping
from pathlib import Path

import networkx as nx
import pandas as pd


def filtrar_nos_temporais(df: pd.DataFrame, excluir: bool) -> pd.DataFrame:
    """Retorna cópia sem triplas com sujeito ou objeto temporal, se solicitado."""
    if not excluir:
        return df.copy()
    flags = ("no_temporal_sujeito", "no_temporal_objeto")
    ausentes = [coluna for coluna in flags if coluna not in df.columns]
    if ausentes:
        raise ValueError(f"colunas de temporalidade ausentes: {', '.join(ausentes)}")
    temporal = _flag(df, flags[0]) | _flag(df, flags[1])
    return df.loc[~temporal].copy()


def filtrar_nos_nao_entidade(df: pd.DataFrame, excluir: bool) -> pd.DataFrame:
    """Retorna cópia sem triplas cujo sujeito ou objeto é quantidade/palavra funcional, se solicitado."""
    if not excluir:
        return df.copy()
    flags = ("no_nao_entidade_sujeito", "no_nao_entidade_objeto")
    ausentes = [coluna for coluna in flags if coluna not in df.columns]
    if ausentes:
        raise ValueError(f"colunas de nó não-entidade ausentes: {', '.join(ausentes)}")
    nao_entidade = _flag(df, flags[0]) | _flag(df, flags[1])
    return df.loc[~nao_entidade].copy()


def selecionar_colunas_nos(df: pd.DataFrame, unificar_persona: bool) -> tuple[str, str]:
    """Escolhe nós de persona ou nós brutos conforme a configuração da rede."""
    colunas = ("sujeito_rede", "objeto_rede") if unificar_persona else ("sujeito_no", "objeto_no")
    ausentes = [coluna for coluna in colunas if coluna not in df.columns]
    if ausentes:
        if unificar_persona:
            raise ValueError(
                "grafo.unificar_persona está ativo, mas faltam as colunas: "
                + ", ".join(ausentes)
            )
        raise ValueError("colunas de nós brutos ausentes: " + ", ".join(ausentes))
    return colunas


def filtrar_pares_por_evidencia(df: pd.DataFrame, sujeito_col: str, objeto_col: str,
                                min_posts: int = 1, min_frases: int = 1) -> pd.DataFrame:
    """Mantem pares sustentados por posts e formulacoes textuais distintas."""
    if min_posts < 1 or min_frases < 1:
        raise ValueError("limiares de posts e frases devem ser >= 1")
    if min_posts == min_frases == 1:
        return df.copy()
    colunas = [sujeito_col, objeto_col]
    evidencias = df.groupby(colunas, dropna=False).agg(
        n_posts=("post_id", "nunique"), n_frases=("sentenca", "nunique"))
    validos = evidencias.index[(evidencias.n_posts >= min_posts) &
                               (evidencias.n_frases >= min_frases)]
    pares = pd.MultiIndex.from_frame(df[colunas])
    return df.loc[pares.isin(validos)].copy()


def filtrar_autolacos_persona(df: pd.DataFrame, sujeito_col: str, objeto_col: str,
                              excluir: bool = True) -> pd.DataFrame:
    """Retira laços de persona da rede, preservando as triplas brutas."""
    if not excluir:
        return df.copy()
    sujeito = df[sujeito_col].fillna("").astype(str)
    objeto = df[objeto_col].fillna("").astype(str)
    autolaco = sujeito.str.startswith("persona:") & sujeito.eq(objeto)
    return df.loc[~autolaco].copy()


def _flag(df: pd.DataFrame, coluna: str) -> pd.Series:
    """Flag booleana lida de bool ou de texto ("True"/"False"); ausente ou vazia conta como False."""
    return df[coluna].astype(str).eq("True")


def montar_rede(df: pd.DataFrame, g_cfg: Mapping, id_col: str,
                relatorio: dict | None = None) -> tuple[nx.MultiDiGraph, nx.DiGraph, pd.DataFrame]:
    """Triplas -> (MultiDiGraph de auditoria, DiGraph agregado, triplas que entraram).

    Aplica os filtros de ``params.grafo`` na ordem do notebook 03, agrega por par sujeito->objeto
    (``peso`` = nº de triplas; ``verbos``/``rotulo``/``verbo_principal``) e corta ``peso < min_frequencia``
    nas duas estruturas. ``relatorio`` (opcional) recebe as contagens de cada filtro.
    """
    from collections import Counter

    import svo_utils as su

    rel = relatorio if relatorio is not None else {}
    rel["triplas_entrada"] = len(df)
    df_rede = df[df["sujeito_no"] != su.AGENTE_IMPLICITO].copy()
    rel["agente_implicito"] = len(df) - len(df_rede)

    def _tirar(nome: str, mascara: pd.Series) -> None:
        nonlocal df_rede
        rel[nome] = int(mascara.sum())
        df_rede = df_rede[~mascara].copy()

    if g_cfg.get("excluir_objeto_via_fallback", False):
        _tirar("objeto_via_fallback", _flag(df_rede, "objeto_via_fallback"))
    if g_cfg.get("excluir_duplicidade", False):
        _tirar("duplicidade", _flag(df_rede, "sujeitos_multiplos") | _flag(df_rede, "objetos_multiplos"))
    if g_cfg.get("excluir_no_generico", False):
        _tirar("no_generico", _flag(df_rede, "no_generico_sujeito") | _flag(df_rede, "no_generico_objeto"))
    if g_cfg.get("excluir_sujeito_oculto", False):
        _tirar("sujeito_oculto", _flag(df_rede, "sujeito_oculto"))
    n = len(df_rede)
    df_rede = filtrar_nos_temporais(df_rede, excluir=g_cfg.get("excluir_no_temporal", False))
    rel["no_temporal"] = n - len(df_rede)
    n = len(df_rede)
    df_rede = filtrar_nos_nao_entidade(df_rede, excluir=g_cfg.get("excluir_no_nao_entidade", False))
    rel["no_nao_entidade"] = n - len(df_rede)
    suj, obj = selecionar_colunas_nos(df_rede, unificar_persona=g_cfg.get("unificar_persona", False))
    rel["colunas"] = (suj, obj)
    _tirar("no_vazio", df_rede[[suj, obj]].fillna("").astype(str).apply(lambda c: c.str.strip()).eq("").any(axis=1))
    n = len(df_rede)
    df_rede = filtrar_autolacos_persona(df_rede, suj, obj, g_cfg.get("excluir_autolacos_persona", True))
    rel["autolacos_persona"] = n - len(df_rede)
    n = len(df_rede)
    df_rede = filtrar_pares_por_evidencia(df_rede, suj, obj, min_posts=g_cfg.get("min_posts_distintos", 1),
                                          min_frases=g_cfg.get("min_frases_distintas", 1))
    rel["evidencia"] = n - len(df_rede)
    if "locucao_verbal" in df_rede.columns and g_cfg.get("excluir_locucao_verbal", False):
        _tirar("locucao_verbal", _flag(df_rede, "locucao_verbal"))

    lemas = g_cfg.get("lemas_corrigidos") or {}
    df_rede["verbo_negado"] = [corrigir_lema(v, lemas) for v in df_rede["verbo_negado"]]

    MG = nx.MultiDiGraph()
    for r in df_rede.itertuples(index=False):
        sentenca, data = getattr(r, "sentenca", ""), getattr(r, "data", "")
        MG.add_edge(getattr(r, suj), getattr(r, obj), verbo=r.verbo_negado, post_id=str(getattr(r, id_col)),
                    voz_passiva=str(r.voz_passiva) == "True", negacao=str(r.negacao) == "True",
                    sentenca=sentenca if isinstance(sentenca, str) else "",
                    data="" if pd.isna(data) else str(data))
    G = nx.DiGraph()
    for u, v, d in MG.edges(data=True):
        if G.has_edge(u, v):
            G[u][v]["peso"] += 1
            G[u][v]["_verbos"][d["verbo"]] += 1
        else:
            G.add_edge(u, v, peso=1, _verbos=Counter({d["verbo"]: 1}))
    for u, v, d in G.edges(data=True):
        d["verbo_principal"] = d["_verbos"].most_common(1)[0][0]
        d["verbos"] = "|".join(f"{k}:{c}" for k, c in d["_verbos"].most_common())
        d["rotulo"] = rotulo_verbos(d["_verbos"])
        del d["_verbos"]
    rel["mg_arestas"], rel["g_arestas_antes_corte"] = MG.number_of_edges(), G.number_of_edges()

    fracas = [(u, v) for u, v, d in G.edges(data=True) if d["peso"] < g_cfg.get("min_frequencia", 1)]
    G.remove_edges_from(fracas)
    G.remove_nodes_from(list(nx.isolates(G)))
    MG.remove_edges_from([(u, v, k) for u, v, k in MG.edges(keys=True) if not G.has_edge(u, v)])
    MG.remove_nodes_from(list(nx.isolates(MG)))
    rel["arestas_fracas"] = len(fracas)
    return MG, G, df_rede


def corrigir_lema(verbo: str, lemas: Mapping[str, str]) -> str:
    """Troca a forma flexionada que o lematizador deixou passar pelo infinitivo, mantendo o ``nao-``."""
    base = str(verbo).removeprefix("nao-")
    limpo = base.strip("\u200b\u200c\u200d")
    return str(verbo)[:len(str(verbo)) - len(base)] + lemas.get(limpo, limpo)


def rotulo_verbos(contagem: Mapping[str, int]) -> str:
    """Rótulo da aresta: todos os verbos do par, do mais ao menos frequente, separados por ' - '."""
    return " - ".join(v for v, _ in sorted(contagem.items(), key=lambda item: (-item[1], item[0])))


_TEMPLATE_REDE = Path(__file__).parent / "templates" / "rede_interativa.html"


def posicoes_da_rede(G, seed: int) -> dict[str, tuple[int, int]]:
    """Posição de cada nó na página, em pixels do desenho; a mesma semente dá as mesmas posições."""
    n = G.number_of_nodes()
    if n < 2:
        return {no: (0, 0) for no in G}
    pos = nx.spring_layout(nx.Graph(G), seed=seed, iterations=60, k=2 / n ** 0.5, scale=60 * n ** 0.5)
    return {no: (round(float(x)), round(float(y))) for no, (x, y) in pos.items()}


def dados_rede_interativa(G, MG, tendencia: Mapping[str, float], grau: Mapping[str, float],
                          rodada: str = "", seed: int = 42, pagina: Mapping | None = None) -> dict:
    """Dados da página interativa: um nó por nó de `G` (grau ponderado, tendência agente, nº de vezes
    como sujeito e como objeto) e uma aresta por par de `G`, com os verbos contados, o peso, os posts
    de origem e os trechos (`[sentença, post_id, verbos, data]`, uma entrada por sentença distinta, inteira,
    em ordem cronológica) tirados de `MG` (uma aresta por tripla). `triplas` traz cada uma
    (`[verbo, post_id, data, índice em trechos ou -1, passiva, negação]`): é dela que a página recalcula a
    rede ao filtrar por verbo ou período. Datas em `AAAA-MM-DD`, vazias quando faltam.
    `pagina` = `grafo.pagina`: acima de `limite_layout_navegador` nós, cada nó leva a posição pronta (`x`, `y`) e
    `meta.nos_iniciais` diz quantos a página mostra ao abrir."""
    verbos, posts = defaultdict(lambda: defaultdict(int)), defaultdict(set)
    trechos = defaultdict(dict)  # par -> {(post_id, sentenca): (verbos, data)}
    triplas = defaultdict(list)  # par -> [(verbo, post_id, data, sentenca, passiva, negacao)]
    passiva, negacao = defaultdict(int), defaultdict(int)
    saida, entrada = defaultdict(int), defaultdict(int)
    for u, v, d in MG.edges(data=True):
        verbos[(u, v)][d["verbo"]] += 1
        posts[(u, v)].add(str(d["post_id"]))
        sentenca, data = (d.get("sentenca") or "").strip(), d.get("data") or ""
        triplas[(u, v)].append((d["verbo"], str(d["post_id"]), data[:10], sentenca,
                                int(bool(d.get("voz_passiva", False))), int(bool(d.get("negacao", False)))))
        if sentenca:
            vs, _ = trechos[(u, v)].setdefault((str(d["post_id"]), sentenca), ([], data))
            if d["verbo"] not in vs:
                vs.append(d["verbo"])
        passiva[(u, v)] += bool(d.get("voz_passiva", False))
        negacao[(u, v)] += bool(d.get("negacao", False))
        saida[u] += 1
        entrada[v] += 1
    nos = [{"id": str(n), "grau": float(grau[n]), "tend": float(tendencia[n]),
            "saida": saida[n], "entrada": entrada[n]} for n in G.nodes()]
    arestas = []
    for i, (u, v, d) in enumerate(G.edges(data=True)):
        contagem = sorted(verbos[(u, v)].items(), key=lambda item: (-item[1], item[0]))
        ordem = sorted(trechos[(u, v)].items(), key=lambda item: (not item[1][1], item[1][1]))  # sem data por último
        indice = {chave: j for j, (chave, _) in enumerate(ordem)}
        arestas.append({"id": f"a{i}", "from": str(u), "to": str(v), "peso": int(d["peso"]),
                        "verbos": [[k, c] for k, c in contagem], "posts": sorted(posts[(u, v)]),
                        "passiva": passiva[(u, v)], "negacao": negacao[(u, v)],
                        "trechos": [[" ".join(t.split()), pid, sorted(vs), data[:10]] for (pid, t), (vs, data) in ordem],
                        "triplas": [[verbo, pid, data, indice.get((pid, t), -1), pas, neg]
                                    for verbo, pid, data, t, pas, neg in triplas[(u, v)]]})
    meta = {"rodada": rodada, "seed": seed, "nos": G.number_of_nodes(), "pares": G.number_of_edges(),
            "triplas": MG.number_of_edges(),
            "posts": len({str(d["post_id"]) for _, _, d in MG.edges(data=True)})}
    if pagina and len(nos) > pagina["limite_layout_navegador"]:
        pos = posicoes_da_rede(G, seed)
        for no, n in zip(nos, G.nodes()):
            no["x"], no["y"] = pos[n]
        meta["nos_iniciais"] = min(pagina["nos_iniciais"], len(nos))
    return {"meta": meta, "nodes": nos, "edges": arestas}


def rede_interativa(G, MG, tendencia: Mapping[str, float], grau: Mapping[str, float], destino: Path,
                    seed: int = 42, titulo: str | None = None, pagina: Mapping | None = None) -> dict:
    """Grava a rede como HTML interativo (vis-network): zoom, arrastar nós, busca, filtro por
    verbo e por período e, ao clicar num nó ou numa aresta, as relações, os verbos, o peso, os posts e as
    sentenças de origem com a data. `G` = DiGraph agregado (peso);
    `MG` = MultiDiGraph com uma aresta por tripla (verbo, post_id, sentenca, data). Tamanho do nó pela raiz do grau
    ponderado e cor pela tendência agente (coolwarm, a mesma escala das figuras). O vis-network vai
    embutido no arquivo, que abre no navegador sem internet; só a fonte Geist vem de fora e, sem
    rede, cai na fonte do sistema. `pagina` (`grafo.pagina`): numa rede grande, a página recebe as posições prontas
    e abre só com os nós principais. `titulo` é o texto da aba do navegador
    e do cabeçalho (padrão: a pasta da rodada).
    Devolve os dados gravados na página."""
    from html import escape

    import pyvis

    destino = Path(destino)
    dados = dados_rede_interativa(G, MG, tendencia, grau, rodada=destino.parent.name, seed=seed, pagina=pagina)
    vis_js = (Path(pyvis.__file__).parent / "lib" / "vis-9.1.2" / "vis-network.min.js").read_text(encoding="utf-8")
    dados_js = json.dumps(dados, ensure_ascii=False).replace("</", "<\\/")
    html = (_TEMPLATE_REDE.read_text(encoding="utf-8")
            .replace("__TITULO__", escape(titulo or destino.parent.name))
            .replace("/*__VIS__*/", vis_js.replace("</script", "<\\/script"))
            .replace("/*__DADOS__*/", dados_js))
    destino.write_text(html, encoding="utf-8")
    return dados


def eh_persona(no) -> bool:
    """True se o nó é a persona de um governador (`persona:<slug>`: eu, nós, a gente e o nome dele)."""
    return str(no).startswith("persona:")


def grafo_nao_dirigido(G: nx.DiGraph) -> nx.Graph:
    """Versão não dirigida da rede agregada: A->B e B->A viram uma aresta com os pesos somados."""
    U = nx.Graph()
    U.add_nodes_from(G.nodes())
    for u, v, d in G.edges(data=True):
        peso = d.get("peso", 1)
        if U.has_edge(u, v):
            U[u][v]["peso"] += peso
        else:
            U.add_edge(u, v, peso=peso)
    return U


def rede_sem_persona(U: nx.Graph) -> tuple[nx.Graph, dict]:
    """Remove os nós ``persona:*`` e os isolados que sobram; devolve a rede e a cobertura."""
    R = U.copy()
    R.remove_nodes_from([n for n in U if eh_persona(n)])
    R.remove_nodes_from(list(nx.isolates(R)))
    total = U.number_of_nodes()
    info = {"nos_total": total, "nos_restantes": R.number_of_nodes(),
            "cobertura_nos": R.number_of_nodes() / total if total else 0.0,
            "arestas_restantes": R.number_of_edges()}
    return R, info


def _peso(ponderado: bool):
    return "peso" if ponderado else None


def comunidades_louvain(R: nx.Graph, semente: int, ponderado: bool = True) -> list[frozenset]:
    """Partição de Louvain (networkx); lista vazia se a rede não tem arestas."""
    if R.number_of_edges() == 0:
        return []
    return [frozenset(c) for c in nx.community.louvain_communities(R, weight=_peso(ponderado), seed=semente)]


def modularidade(R: nx.Graph, comunidades, ponderado: bool = True) -> float:
    """Modularidade Q da partição (Newman); `nan` em rede sem arestas ou sem comunidades."""
    if R.number_of_edges() == 0 or not comunidades:
        return float("nan")
    return nx.community.modularity(R, comunidades, weight=_peso(ponderado))


def grafo_grau_preservado(R: nx.Graph, trocas_por_aresta: int, semente: int) -> nx.Graph | None:
    """Cópia com arestas trocadas (Maslov–Sneppen) preservando o grau de cada nó; None se impossível.

    ``double_edge_swap`` não carrega atributos: o resultado é sem peso.
    """
    H = nx.Graph()
    H.add_nodes_from(R.nodes())
    H.add_edges_from(R.edges())
    nswap = trocas_por_aresta * H.number_of_edges()
    try:
        nx.double_edge_swap(H, nswap=nswap, max_tries=100 * nswap, seed=semente)
    except (nx.NetworkXError, nx.NetworkXAlgorithmError):
        return None
    return H


def nulo_grau_preservado(R: nx.Graph, n: int, trocas_por_aresta: int, semente: int) -> list[float]:
    """Q (sem peso) do Louvain em ``n`` redes de grau preservado; lista vazia se a troca for impossível."""
    qs = []
    for i in range(n):
        H = grafo_grau_preservado(R, trocas_por_aresta, semente + i)
        if H is None:
            return []
        qs.append(modularidade(H, comunidades_louvain(H, semente + i, ponderado=False), ponderado=False))
    return qs


def z_score(obs: float, nulos: list[float]) -> float:
    """Quantos desvios-padrão o valor observado fica acima da média do modelo nulo; `nan` com menos de 2
    redes nulas ou desvio zero."""
    if len(nulos) < 2:
        return float("nan")
    media = sum(nulos) / len(nulos)
    dp = math.sqrt(sum((q - media) ** 2 for q in nulos) / (len(nulos) - 1))
    return (obs - media) / dp if dp > 0 else float("nan")


def classificar_radicchi(R: nx.Graph, comunidade: frozenset, ponderado: bool = False) -> dict:
    """Comunidade forte (todo nó com k_int > k_ext) e fraca (soma k_int > soma k_ext), Radicchi et al. (2004)."""
    forte, k_int, k_ext = True, 0, 0
    for no in comunidade:
        i = e = 0
        for viz, d in R[no].items():
            w = d.get("peso", 1) if ponderado else 1
            if viz in comunidade:
                i += w
            else:
                e += w
        k_int, k_ext = k_int + i, k_ext + e
        forte = forte and i > e
    return {"forte": forte, "fraca": k_int > k_ext, "k_int": k_int, "k_ext": k_ext}


def _rotulos_comuns(p1: list[frozenset], p2: list[frozenset]) -> tuple[list[int], list[int]]:
    r1 = {n: i for i, c in enumerate(p1) for n in c}
    r2 = {n: i for i, c in enumerate(p2) for n in c}
    comuns = sorted(set(r1) & set(r2), key=str)
    return [r1[n] for n in comuns], [r2[n] for n in comuns]


def ari_entre_particoes(p1: list[frozenset], p2: list[frozenset]) -> float | None:
    """ARI só sobre os nós presentes nas duas partições; None com menos de 2 nós em comum."""
    from sklearn.metrics import adjusted_rand_score

    a, b = _rotulos_comuns(p1, p2)
    return float(adjusted_rand_score(a, b)) if len(a) >= 2 else None


def _resumo_aris(aris: list) -> dict:
    import numpy as np

    validos = [a for a in aris if a is not None]
    if not validos:
        return {"ari_mediano": float("nan"), "ari_p05": float("nan"), "ari_min": float("nan"),
                "n_validos": 0, "n_descartados": len(aris)}
    return {"ari_mediano": float(np.median(validos)), "ari_p05": float(np.percentile(validos, 5)),
            "ari_min": float(min(validos)), "n_validos": len(validos), "n_descartados": len(aris) - len(validos)}


def estabilidade_sementes(R: nx.Graph, sementes: list[int], ponderado: bool = True) -> dict:
    """ARI de cada semente contra a partição da primeira."""
    base = comunidades_louvain(R, sementes[0], ponderado)
    aris = [ari_entre_particoes(base, comunidades_louvain(R, s, ponderado)) for s in sementes[1:]]
    r = _resumo_aris(aris)
    return {"ari_mediano": r["ari_mediano"], "ari_min": r["ari_min"], "n": len(aris)}


def reamostrar_posts(df: pd.DataFrame, id_col: str, estrato: str, rng) -> pd.DataFrame:
    """Bootstrap de posts com reposição dentro de cada estrato; ``_post_bootstrap`` identifica cada sorteio."""
    partes = []
    for valor, grupo in df.groupby(estrato, sort=True, dropna=False):
        ids = sorted(grupo[id_col].unique())
        sorteio = rng.choice(ids, size=len(ids), replace=True)
        for k, pid in enumerate(sorteio):
            x = grupo[grupo[id_col] == pid].copy()
            x["_post_bootstrap"] = f"{pid}#{k}"
            partes.append(x)
    return pd.concat(partes, ignore_index=True)


def _particao_sem_persona(df: pd.DataFrame, g_cfg: Mapping, id_col: str, semente: int, ponderado: bool):
    _, G, _ = montar_rede(df, g_cfg, id_col)
    R, _ = rede_sem_persona(grafo_nao_dirigido(G))
    return comunidades_louvain(R, semente, ponderado)


def estabilidade_bootstrap(df_rede: pd.DataFrame, g_cfg: Mapping, id_col: str, n: int, semente: int,
                           estrato: str = "governador", ponderado: bool = True) -> dict:
    """ARI da partição sem persona em reamostras de posts (estratificadas) contra a partição original."""
    import numpy as np

    rng = np.random.default_rng(semente)
    base = _particao_sem_persona(df_rede, g_cfg, id_col, semente, ponderado)
    aris = [ari_entre_particoes(base, _particao_sem_persona(reamostrar_posts(df_rede, id_col, estrato, rng),
                                                             g_cfg, id_col, semente, ponderado))
            for _ in range(n)]
    r = _resumo_aris(aris)
    return {k: r[k] for k in ("ari_mediano", "ari_p05", "n_validos", "n_descartados")}


def estrutura_alem_da_estrela(z: float, ari_sementes: float, ari_bootstrap: float | None, cfg: Mapping) -> bool:
    """Estrutura além da estrela: z(Q) > z_minimo e partição estável entre sementes e (se houver posts) no bootstrap."""
    def ok(valor, minimo):
        return valor is not None and not math.isnan(valor) and valor >= minimo

    if z is None or math.isnan(z) or z <= cfg["z_minimo"]:
        return False
    if not ok(ari_sementes, cfg["ari_sementes_minimo"]):
        return False
    return ari_bootstrap is None or ok(ari_bootstrap, cfg["ari_bootstrap_minimo"])


def intermediacao_sem_persona(G: nx.DiGraph) -> dict[str, float]:
    """Intermediação (dirigida, normalizada) na rede sem ``persona:*`` e sem os isolados que sobram."""
    H = G.copy()
    H.remove_nodes_from([n for n in G if eh_persona(n)])
    H.remove_nodes_from(list(nx.isolates(H)))
    return nx.betweenness_centrality(H) if H.number_of_nodes() else {}


def metricas_nos(G: nx.DiGraph) -> pd.DataFrame:
    """Métricas por nó do notebook 03 (grau, PageRank, intermediação, tendência agente) + intermediação sem persona."""
    in_p, out_p = dict(G.in_degree(weight="peso")), dict(G.out_degree(weight="peso"))
    btw, pr = nx.betweenness_centrality(G), nx.pagerank(G, weight="peso")
    sem = intermediacao_sem_persona(G)
    nos = list(G.nodes())
    met = pd.DataFrame({
        "no": nos,
        "in_degree": [G.in_degree(n) for n in nos],
        "out_degree": [G.out_degree(n) for n in nos],
        "in_ponderado": [in_p[n] for n in nos],
        "out_ponderado": [out_p[n] for n in nos],
        "betweenness": [btw[n] for n in nos],
        "pagerank": [pr[n] for n in nos],
    })
    met["grau_ponderado"] = met["in_ponderado"] + met["out_ponderado"]
    met["tendencia_agente"] = (met["out_ponderado"] / met["grau_ponderado"]).round(3)
    met["intermediacao_sem_persona"] = [sem.get(n, 0.0) if not eh_persona(n) else float("nan") for n in nos]
    return met.sort_values(["grau_ponderado", "pagerank"], ascending=False).reset_index(drop=True)
