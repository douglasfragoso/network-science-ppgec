import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import networkx as nx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rede_utils as ru  # noqa: E402


def test_filtrar_nos_nao_entidade_ligado_desligado_e_exige_colunas():
    original = pd.DataFrame({
        "sujeito_no": ["persona:raquellyra", "persona:raquellyra", "um"],
        "objeto_no": ["km", "escola", "obra"],
        "no_nao_entidade_sujeito": [False, False, True],
        "no_nao_entidade_objeto": [True, False, False],
    })
    snapshot = original.copy(deep=True)

    filtrado = ru.filtrar_nos_nao_entidade(original, excluir=True)
    assert filtrado.objeto_no.tolist() == ["escola"]
    assert original.equals(snapshot)
    assert len(ru.filtrar_nos_nao_entidade(original, excluir=False)) == 3
    with pytest.raises(ValueError, match="não-entidade"):
        ru.filtrar_nos_nao_entidade(original[["sujeito_no", "objeto_no"]], excluir=True)


def test_filtrar_nos_temporais_ligado_desligado_sem_mutar_entrada():
    original = pd.DataFrame({
        "sujeito_no": ["persona:raquellyra", "governo", "governo"],
        "objeto_no": ["dia", "escola", "dia das mães"],
        "no_temporal_sujeito": [False, False, False],
        "no_temporal_objeto": [True, False, False],
    })
    snapshot = original.copy(deep=True)

    sem_temporais = ru.filtrar_nos_temporais(original, excluir=True)
    assert len(sem_temporais) == 2
    assert "dia" not in sem_temporais.objeto_no.tolist()
    assert original.equals(snapshot)

    todos = ru.filtrar_nos_temporais(original, excluir=False)
    assert len(todos) == 3
    assert todos is not original
    assert original.equals(snapshot)


def test_selecionar_colunas_de_nos_por_configuracao():
    df = pd.DataFrame(columns=["sujeito_no", "objeto_no", "sujeito_rede", "objeto_rede"])
    assert ru.selecionar_colunas_nos(df, unificar_persona=True) == ("sujeito_rede", "objeto_rede")
    assert ru.selecionar_colunas_nos(df, unificar_persona=False) == ("sujeito_no", "objeto_no")

    with pytest.raises(ValueError, match="sujeito_rede.*objeto_rede"):
        ru.selecionar_colunas_nos(pd.DataFrame(columns=["sujeito_no", "objeto_no"]), True)


def test_rede_conjunta_separa_personas_e_filtro_temporal_e_reversivel():
    df = pd.DataFrame({
        "sujeito_no": ["nós", "nós", "nós"],
        "objeto_no": ["escola", "posto", "dia"],
        "sujeito_rede": ["persona:raquellyra", "persona:rafaelfonteles", "persona:raquellyra"],
        "objeto_rede": ["escola", "posto", "dia"],
        "no_temporal_sujeito": [False, False, False],
        "no_temporal_objeto": [False, False, True],
    })
    col_suj, col_obj = ru.selecionar_colunas_nos(df, True)
    sem_tempo = ru.filtrar_nos_temporais(df, True)
    grafo = nx.MultiDiGraph()
    grafo.add_edges_from(sem_tempo[[col_suj, col_obj]].itertuples(index=False, name=None))
    assert {n for n in grafo if str(n).startswith("persona:")} == {
        "persona:raquellyra", "persona:rafaelfonteles"
    }
    assert "dia" not in grafo
    assert "nós" not in grafo

    com_tempo = ru.filtrar_nos_temporais(df, False)
    assert ("persona:raquellyra", "dia") in set(com_tempo[[col_suj, col_obj]].itertuples(index=False, name=None))
    col_suj_raw, col_obj_raw = ru.selecionar_colunas_nos(df, False)
    assert ("nós", "dia") in set(com_tempo[[col_suj_raw, col_obj_raw]].itertuples(index=False, name=None))


def test_filtro_de_evidencia_exige_posts_e_frases_distintos_sem_mutar():
    df = pd.DataFrame({
        "sujeito_rede": ["a"] * 8,
        "objeto_rede": ["texto"] * 3 + ["eco"] * 3 + ["projeto"] * 2,
        "post_id": ["1", "2", "3", "4", "4", "4", "5", "6"],
        "sentenca": ["mesma"] * 3 + ["a", "b", "c", "x", "y"],
    })
    original = df.copy(deep=True)
    filtrado = ru.filtrar_pares_por_evidencia(
        df, "sujeito_rede", "objeto_rede", min_posts=3, min_frases=3)
    assert filtrado.empty
    assert df.equals(original)
    sem_corte = ru.filtrar_pares_por_evidencia(df, "sujeito_rede", "objeto_rede", 1, 1)
    assert len(sem_corte) == len(df)
    assert sem_corte is not df


def test_filtro_de_evidencia_mantem_par_com_tres_posts_e_tres_frases():
    df = pd.DataFrame({"sujeito_rede": ["a"] * 3, "objeto_rede": ["b"] * 3,
                       "post_id": ["1", "2", "3"], "sentenca": ["um", "dois", "tres"]})
    resultado = ru.filtrar_pares_por_evidencia(df, "sujeito_rede", "objeto_rede", 3, 3)
    assert len(resultado) == 3


def test_filtro_de_autolaco_persona_e_reversivel():
    df = pd.DataFrame({
        "sujeito_rede": ["persona:raquellyra", "persona:raquellyra", "governo"],
        "objeto_rede": ["persona:raquellyra", "obra", "governo"],
        "post_id": ["1", "2", "3"],
    })
    sem_laco = ru.filtrar_autolacos_persona(df, "sujeito_rede", "objeto_rede", True)
    assert sem_laco.post_id.tolist() == ["2", "3"]
    assert len(ru.filtrar_autolacos_persona(df, "sujeito_rede", "objeto_rede", False)) == 3
    assert len(df) == 3


def test_corrigir_lema_troca_a_forma_e_mantem_a_negacao():
    lemas = {"quer": "querer", "demos": "dar"}
    assert [ru.corrigir_lema(v, lemas) for v in ("quer", "nao-quer", "\u200cdemos", "ter", "nao-ter")] == [
        "querer", "nao-querer", "dar", "ter", "nao-ter"]


def test_rotulo_traz_todos_os_verbos_do_par_por_frequencia():
    from collections import Counter
    assert ru.rotulo_verbos(Counter({"reformar": 1, "entregar": 2})) == "entregar - reformar"
    # empate: ordem alfabetica, para o rotulo nao mudar entre execucoes
    assert ru.rotulo_verbos(Counter({"mirar": 1, "extrair": 1, "confundir": 1})) == "confundir - extrair - mirar"
    assert ru.rotulo_verbos({"nao-aceitar": 3}) == "nao-aceitar"


def test_rede_interativa_grava_html_com_verbos_e_posts_de_cada_aresta(tmp_path):
    MG = nx.MultiDiGraph()
    MG.add_edge("persona:raquellyra", "escola", verbo="entregar", post_id="111", sentenca="Entreguei a escola.")
    MG.add_edge("persona:raquellyra", "escola", verbo="entregar", post_id="222", sentenca="  ")
    MG.add_edge("persona:raquellyra", "escola", verbo="reformar", post_id="111", sentenca="Entreguei a escola.")
    MG.add_edge("governo", "hospital", verbo="nao-fechar", post_id="333", sentenca="x" * 400)
    G = nx.DiGraph()
    G.add_edge("persona:raquellyra", "escola", peso=3, rotulo="entregar - reformar")
    G.add_edge("governo", "hospital", peso=1, rotulo="nao-fechar")
    tend = {"persona:raquellyra": 1.0, "escola": 0.0, "governo": 1.0, "hospital": 0.0}
    grau = {"persona:raquellyra": 3, "escola": 3, "governo": 1, "hospital": 1}

    destino = tmp_path / "rede_interativa.html"
    dados = ru.rede_interativa(G, MG, tend, grau, destino)

    assert destino.exists()
    assert len(dados["nodes"]) == 4 and len(dados["edges"]) == 2
    aresta = next(e for e in dados["edges"] if e["to"] == "escola")
    assert aresta["verbos"] == [["entregar", 2], ["reformar", 1]]
    assert aresta["peso"] == 3 and aresta["posts"] == ["111", "222"]
    # um trecho por sentenca distinta (verbos da mesma sentenca juntos); sentenca vazia nao vira trecho
    assert aresta["trechos"] == [["Entreguei a escola.", "111", ["entregar", "reformar"], ""]]
    longo = next(e for e in dados["edges"] if e["to"] == "hospital")["trechos"][0][0]
    assert longo == "x" * 400  # a frase vai inteira: a pagina e que abrevia
    persona = next(n for n in dados["nodes"] if n["id"] == "persona:raquellyra")
    assert persona["saida"] == 3 and persona["entrada"] == 0
    assert dados["meta"] | {"rodada": None} == {"rodada": None, "seed": 42, "nos": 4, "pares": 2,
                                                "triplas": 4, "posts": 3}
    html = destino.read_text(encoding="utf-8")
    assert "reformar" in html and "persona:raquellyra" in html and "Entreguei a escola." in html
    # o vis-network vai embutido: abre sem internet
    assert "new vis.Network" in html and "vis.DataSet" in html and "/*__" not in html
    assert "cdnjs.cloudflare.com" not in html and "unpkg.com" not in html
    # titulo da aba e do cabecalho: a pasta da rodada, ou o texto pedido (escapado)
    assert f"<title>Rede narrativa · {tmp_path.name}</title>" in html
    ru.rede_interativa(G, MG, tend, grau, destino, titulo="SVO & LLM")
    html = destino.read_text(encoding="utf-8")
    assert "<title>Rede narrativa · SVO &amp; LLM</title>" in html and "<span>SVO &amp; LLM</span>" in html


def test_dados_rede_interativa_traz_cada_tripla_com_data_e_trechos_em_ordem_cronologica():
    MG = nx.MultiDiGraph()
    MG.add_edge("a", "b", verbo="ver", post_id="3", sentenca="sem data", data="")
    MG.add_edge("a", "b", verbo="ver", post_id="2", sentenca="depois", data="2024-05-02 01:00:00", voz_passiva=True)
    MG.add_edge("a", "b", verbo="nao-ter", post_id="1", sentenca="antes", data="2023-01-24 01:26:00", negacao=True)
    MG.add_edge("a", "b", verbo="ter", post_id="1", sentenca=" ", data="2023-01-24 01:26:00")
    G = nx.DiGraph()
    G.add_edge("a", "b", peso=4)
    aresta = ru.dados_rede_interativa(G, MG, {"a": 1.0, "b": 0.0}, {"a": 4, "b": 4})["edges"][0]

    assert [(t[0], t[3]) for t in aresta["trechos"]] == [("antes", "2023-01-24"), ("depois", "2024-05-02"),
                                                         ("sem data", "")]
    # [verbo, post, data, indice em trechos (-1 sem sentenca), passiva, negacao]
    assert aresta["triplas"] == [["ver", "3", "", 2, 0, 0], ["ver", "2", "2024-05-02", 1, 1, 0],
                                 ["nao-ter", "1", "2023-01-24", 0, 0, 1], ["ter", "1", "2023-01-24", -1, 0, 0]]
    assert len(aresta["triplas"]) == aresta["peso"]


PAGINA = {"limite_layout_navegador": 500, "nos_iniciais": 150}


def _estrela(n):
    """Rede com ``n`` nos: um centro ligado a todos os outros."""
    MG, G = nx.MultiDiGraph(), nx.DiGraph()
    G.add_nodes_from(["centro"][:n])
    MG.add_nodes_from(G)
    for i in range(n - 1):
        MG.add_edge("centro", f"n{i}", verbo="ver", post_id=str(i))
        G.add_edge("centro", f"n{i}", peso=1)
    return G, MG, dict.fromkeys(G, 0.5), dict.fromkeys(G, 1)


def test_ate_o_limite_os_dados_da_pagina_nao_mudam():
    rede = _estrela(500)
    assert ru.dados_rede_interativa(*rede, pagina=PAGINA) == ru.dados_rede_interativa(*rede)


def test_acima_do_limite_a_pagina_recebe_as_posicoes_prontas():
    rede = _estrela(501)
    d, de_novo = (ru.dados_rede_interativa(*rede, pagina=PAGINA) for _ in range(2))
    assert d["meta"]["nos_iniciais"] == 150 and d["meta"]["nos"] == 501
    assert all(isinstance(n[c], int) for n in d["nodes"] for c in "xy")
    assert len({(n["x"], n["y"]) for n in d["nodes"]}) > 490
    assert d == de_novo                                                  # mesma semente, mesmas posicoes
    assert d["nodes"] != ru.dados_rede_interativa(*rede, seed=7, pagina=PAGINA)["nodes"]


def test_nos_iniciais_nao_passa_do_tamanho_da_rede():
    d = ru.dados_rede_interativa(*_estrela(20), pagina={"limite_layout_navegador": 10, "nos_iniciais": 150})
    assert d["meta"]["nos_iniciais"] == 20


def test_posicoes_de_rede_vazia_ou_de_um_no():
    assert ru.posicoes_da_rede(nx.DiGraph(), 42) == {}
    G = nx.DiGraph()
    G.add_node("a")
    assert ru.posicoes_da_rede(G, 42) == {"a": (0, 0)}
    d = ru.dados_rede_interativa(*_estrela(1), pagina={"limite_layout_navegador": 0, "nos_iniciais": 150})
    assert d["meta"]["nos_iniciais"] == 1 and (d["nodes"][0]["x"], d["nodes"][0]["y"]) == (0, 0)


def test_montar_rede_leva_a_data_do_post_para_cada_tripla():
    df = _triplas_de_mao()
    MG, _, _ = ru.montar_rede(df, CFG_REDE, "post_id")
    assert {d["data"] for *_, d in MG.edges(data=True)} == {""}
    df["data"] = ["2023-01-24 01:26:00", None, float("nan"), "2024-01-01 00:00:00"]
    MG, _, _ = ru.montar_rede(df, CFG_REDE, "post_id")
    assert {d["post_id"]: d["data"] for *_, d in MG.edges(data=True)} == {"1": "2023-01-24 01:26:00", "2": "", "3": ""}


def _triplas_de_mao():
    base = dict(voz_passiva=False, negacao=False, objeto_via_fallback=False, sujeitos_multiplos=False,
                objetos_multiplos=False, no_generico_sujeito=False, no_generico_objeto=False,
                sujeito_oculto=False, sujeito_herdado=False, no_temporal_sujeito=False,
                no_temporal_objeto=False, no_nao_entidade_sujeito=False, no_nao_entidade_objeto=False,
                locucao_verbal=False)
    linhas = [
        ("1", "eu", "persona:raquellyra", "entregar", "escola", "escola", "frase 1"),
        ("2", "eu", "persona:raquellyra", "reformar", "escola", "escola", "frase 2"),
        ("3", "eu", "persona:raquellyra", "entregar", "obra", "obra", "frase 3"),
        ("4", "que", "que", "beneficiar", "obra", "obra", "frase 4"),
    ]
    df = pd.DataFrame([dict(base, post_id=p, sujeito_no=s, sujeito_rede=sr, verbo_negado=v, verbo=v,
                            objeto_no=o, objeto_rede=orr, sentenca=f) for p, s, sr, v, o, orr, f in linhas])
    df.loc[3, "no_generico_sujeito"] = True
    return df


CFG_REDE = {"min_frequencia": 1, "excluir_objeto_via_fallback": True, "excluir_duplicidade": True,
            "excluir_no_generico": True, "excluir_sujeito_oculto": False, "excluir_no_temporal": True,
            "excluir_no_nao_entidade": True, "unificar_persona": True, "excluir_autolacos_persona": True,
            "excluir_locucao_verbal": True}


def test_montar_rede_agrega_peso_corta_min_frequencia_e_mantem_mg_igual_a_g():
    MG, G, df_rede = ru.montar_rede(_triplas_de_mao(), CFG_REDE, "post_id")
    assert G["persona:raquellyra"]["escola"]["peso"] == 2
    assert G["persona:raquellyra"]["escola"]["rotulo"] == "entregar - reformar"
    assert "que" not in G
    assert len(df_rede) == 3
    assert set(MG.edges()) == set(G.edges())
    assert {d["sentenca"] for *_, d in MG.edges(data=True)} == {"frase 1", "frase 2", "frase 3"}

    MG2, G2, _ = ru.montar_rede(_triplas_de_mao(), dict(CFG_REDE, min_frequencia=2), "post_id")
    assert list(G2.edges()) == [("persona:raquellyra", "escola")]
    assert set(MG2.edges()) == set(G2.edges())


def test_montar_rede_preenche_relatorio_das_contagens():
    relatorio = {}
    ru.montar_rede(_triplas_de_mao(), CFG_REDE, "post_id", relatorio=relatorio)
    assert relatorio["no_generico"] == 1
    assert relatorio["triplas_entrada"] == 4


@pytest.mark.parametrize("vazio", ["", "  ", None, float("nan")])
@pytest.mark.parametrize("ponta", ["sujeito_no", "objeto_no"])
def test_montar_rede_ignora_tripla_sem_sujeito_ou_sem_objeto(ponta, vazio):
    df = _triplas_de_mao().astype(object)
    df.loc[2, [ponta, ponta.replace("_no", "_rede")]] = vazio
    relatorio = {}
    MG, G, df_rede = ru.montar_rede(df, CFG_REDE, "post_id", relatorio=relatorio)
    assert set(G) == set(MG) == {"persona:raquellyra", "escola"}
    assert (len(df_rede), relatorio["no_vazio"]) == (2, 1)


def test_grafo_nao_dirigido_soma_os_dois_sentidos():
    G = nx.DiGraph()
    G.add_edge("a", "b", peso=2)
    G.add_edge("b", "a", peso=1)
    G.add_edge("b", "c", peso=4)
    U = ru.grafo_nao_dirigido(G)
    assert U.number_of_edges() == 2
    assert U["a"]["b"]["peso"] == 3
    assert U["b"]["c"]["peso"] == 4


def test_rede_sem_persona_remove_personas_e_isolados_e_reporta_cobertura():
    U = nx.Graph()
    for folha in ("f1", "f2", "f3", "f4"):
        U.add_edge("persona:raquellyra", folha, peso=1)
    U.add_edge("f1", "f2", peso=1)
    R, info = ru.rede_sem_persona(U)
    assert set(R.nodes()) == {"f1", "f2"}
    assert info == {"nos_total": 5, "nos_restantes": 2, "cobertura_nos": 2 / 5, "arestas_restantes": 1}


def test_radicchi_forte_fraca_e_nenhuma():
    dois_triangulos = nx.Graph([("a", "b"), ("b", "c"), ("a", "c"), ("d", "e"), ("e", "f"), ("d", "f"), ("c", "d")])
    r = ru.classificar_radicchi(dois_triangulos, frozenset("abc"))
    assert (r["forte"], r["fraca"], r["k_int"], r["k_ext"]) == (True, True, 6, 1)

    so_fraca = nx.Graph([("a", "b"), ("b", "c"), ("a", "c"), ("c", "x"), ("c", "y"), ("c", "z")])
    r = ru.classificar_radicchi(so_fraca, frozenset("abc"))
    assert (r["forte"], r["fraca"]) == (False, True)

    nenhuma = nx.Graph([("a", "b"), ("a", "x"), ("a", "y"), ("b", "z"), ("b", "w")])
    r = ru.classificar_radicchi(nenhuma, frozenset("ab"))
    assert (r["forte"], r["fraca"]) == (False, False)


def test_radicchi_ponderado_usa_peso():
    g = nx.Graph()
    g.add_edge("a", "b", peso=5)
    g.add_edge("a", "x", peso=1)
    g.add_edge("b", "y", peso=1)
    assert ru.classificar_radicchi(g, frozenset("ab"), ponderado=False)["forte"] is False
    assert ru.classificar_radicchi(g, frozenset("ab"), ponderado=True)["forte"] is True


def test_nulo_preserva_grau_exato():
    g = nx.karate_club_graph()
    h = ru.grafo_grau_preservado(g, trocas_por_aresta=10, semente=3)
    assert dict(h.degree()) == dict(g.degree())
    assert set(map(frozenset, h.edges())) != set(map(frozenset, g.edges()))


def test_z_score_alto_em_comunidades_plantadas_e_nan_em_grafo_minimo():
    g = nx.planted_partition_graph(4, 10, 0.8, 0.02, seed=1)
    obs = ru.modularidade(g, ru.comunidades_louvain(g, semente=1, ponderado=False), ponderado=False)
    nulos = ru.nulo_grau_preservado(g, n=30, trocas_por_aresta=10, semente=1)
    assert len(nulos) == 30
    assert ru.z_score(obs, nulos) > 2

    minimo = nx.Graph([("a", "b")])
    assert ru.nulo_grau_preservado(minimo, n=5, trocas_por_aresta=10, semente=1) == []
    assert math.isnan(ru.z_score(0.0, []))


def test_comunidades_em_grafo_vazio_devolve_lista_vazia():
    assert ru.comunidades_louvain(nx.Graph(), semente=1) == []
    assert ru.nulo_grau_preservado(nx.Graph(), n=5, trocas_por_aresta=10, semente=1) == []


def test_ari_ignora_nos_ausentes_e_devolve_none_com_menos_de_dois():
    p1 = [frozenset({"a", "b"}), frozenset({"c", "d"})]
    p2 = [frozenset({"a", "b", "x"}), frozenset({"c", "d"})]
    assert ru.ari_entre_particoes(p1, p2) == 1.0
    assert ru.ari_entre_particoes([frozenset({"a"})], [frozenset({"a", "z"})]) is None


def test_estabilidade_sementes_alta_em_comunidades_plantadas():
    g = nx.planted_partition_graph(4, 10, 0.8, 0.02, seed=1)
    r = ru.estabilidade_sementes(g, list(range(10)), ponderado=False)
    assert r["n"] == 9
    assert r["ari_mediano"] >= 0.8


def test_bootstrap_estratifica_por_governador():
    df = pd.DataFrame({"post_id": [f"p{i}" for i in range(10)],
                       "governador": ["A"] * 5 + ["B"] * 5})
    rng = np.random.default_rng(0)
    for _ in range(20):
        amostra = ru.reamostrar_posts(df, "post_id", "governador", rng)
        assert amostra.groupby("governador")["_post_bootstrap"].nunique().to_dict() == {"A": 5, "B": 5}


def test_estabilidade_bootstrap_descarta_reamostras_sem_rede_residual():
    df = _triplas_de_mao().assign(governador="Raquel Lyra")
    r = ru.estabilidade_bootstrap(df, CFG_REDE, "post_id", n=5, semente=1)
    assert r["n_validos"] == 0 and r["n_descartados"] == 5
    assert math.isnan(r["ari_mediano"])


CRITERIO = {"z_minimo": 2, "ari_sementes_minimo": 0.8, "ari_bootstrap_minimo": 0.5}


def test_criterio_de_estrutura_exige_todas_as_condicoes():
    assert ru.estrutura_alem_da_estrela(2.5, 0.9, 0.6, CRITERIO) is True
    assert ru.estrutura_alem_da_estrela(2.5, 0.7, 0.6, CRITERIO) is False
    assert ru.estrutura_alem_da_estrela(2.5, 0.9, 0.4, CRITERIO) is False
    assert ru.estrutura_alem_da_estrela(float("nan"), 0.9, 0.6, CRITERIO) is False
    assert ru.estrutura_alem_da_estrela(2.5, 0.9, None, CRITERIO) is True   # sem posts (rede sintética)


def test_intermediacao_sem_persona_zero_em_estrela_e_positiva_no_meio_de_cadeia():
    estrela = nx.DiGraph([("persona:x", f) for f in "abcd"])
    assert ru.intermediacao_sem_persona(estrela) == {}
    cadeia = nx.DiGraph([("persona:x", "a"), ("a", "b"), ("b", "c")])
    btw = ru.intermediacao_sem_persona(cadeia)
    assert "persona:x" not in btw
    assert btw["b"] > 0 and btw["a"] == 0 and btw["c"] == 0


def test_metricas_nos_tendencia_agente_e_intermediacao_sem_persona():
    G = nx.DiGraph()
    G.add_edge("persona:x", "a", peso=3)
    G.add_edge("a", "b", peso=1)
    G.add_edge("b", "c", peso=1)
    met = ru.metricas_nos(G).set_index("no")
    assert met.loc["persona:x", "tendencia_agente"] == 1.0
    assert met.loc["a", "in_ponderado"] == 3 and met.loc["a", "out_ponderado"] == 1
    assert met.loc["b", "intermediacao_sem_persona"] > 0
    assert math.isnan(met.loc["persona:x", "intermediacao_sem_persona"])
    assert list(met.columns[:8]) == ["in_degree", "out_degree", "in_ponderado", "out_ponderado",
                                     "betweenness", "pagerank", "grau_ponderado", "tendencia_agente"]


def test_bootstrap_com_estrato_vazio_trata_como_um_estrato_so():
    df = pd.DataFrame({"post_id": ["p1", "p2", "p3"], "governador": [None, float("nan"), None]})
    amostra = ru.reamostrar_posts(df, "post_id", "governador", np.random.default_rng(0))
    assert amostra["_post_bootstrap"].nunique() == 3


def test_filtros_temporal_e_nao_entidade_leem_flags_em_texto():
    """CSV lido com dtype=str: "False" não pode virar True (bool de string não vazia)."""
    df = pd.DataFrame({
        "no_temporal_sujeito": ["False", "False", "True"],
        "no_temporal_objeto": ["False", "", "False"],
        "no_nao_entidade_sujeito": ["False", "False", "False"],
        "no_nao_entidade_objeto": ["True", "False", "False"],
    })
    assert len(ru.filtrar_nos_temporais(df, excluir=True)) == 2
    assert len(ru.filtrar_nos_nao_entidade(df, excluir=True)) == 2
