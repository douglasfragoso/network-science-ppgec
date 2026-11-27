"""Testes da aritmetica de avaliacao (nao dependem do modelo spaCy)."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import avaliacao_svo as av  # noqa: E402


def test_recall_precisao_f1():
    r = av.recall_precisao_f1(n_gold=49, n_extraidas=60, n_match=20)
    assert r["recall"] == 40.8
    assert r["precisao"] == 33.3
    assert r["f1"] == 36.7


def test_recall_precisao_f1_gold_vazio():
    r = av.recall_precisao_f1(n_gold=0, n_extraidas=5, n_match=0)
    assert r["recall"] != r["recall"]  # NaN


def _t(linhas):
    return pd.DataFrame(linhas, columns=["post_id", "sujeito_no", "verbo", "objeto_no"])


EQUIV = [
    {"campo": "objeto", "extraida": "r$", "gold": ["mil", "milhão"], "criterio": "estrito"},
    {"campo": "sujeito", "extraida": "morar bem", "gold": "programa", "criterio": "generoso", "post_id": "1"},
]


def test_casar_triplas_exato_equivalencia_e_um_para_um():
    gold = _t([("1", "governo", "investir", "milhão"), ("1", "programa", "levar", "dignidade"),
               ("1", "nós", "firmar", "convênio"), ("2", "eu", "assinar", "contrato")])
    ext = _t([("1", "governo", "investir", "r$"), ("1", "morar bem", "levar", "dignidade"),
              ("1", "nós", "firmar", "convênio"), ("1", "nós", "firmar", "convênio"),
              ("2", "eu", "assinar", "decreto")])
    det = av.casar_triplas(gold, ext, EQUIV)
    assert list(det.columns) == av.COLUNAS_DETALHE
    assert int(det.match_generoso.sum()) == 3        # exato + r$~milhão + morar bem~programa
    assert int(det.match_estrito.sum()) == 2         # morar bem~programa e so generoso
    duplicada = det[(det.extraida_verbo == "firmar") & (det.gold_verbo == "")]
    assert len(duplicada) == 1                       # a 2a extraida identica nao casa de novo
    assert (det.gold_verbo != "").sum() == 4 and (det.extraida_verbo != "").sum() == 5


def test_casar_triplas_equivalencia_por_instancia_respeita_post_id():
    gold = _t([("2", "programa", "levar", "dignidade")])
    ext = _t([("2", "morar bem", "levar", "dignidade")])
    assert int(av.casar_triplas(gold, ext, EQUIV).match_generoso.sum()) == 0


def test_casar_triplas_equivalencia_por_post_id_nao_string():
    # post_id int64 (nao string) com post_id int na equivalencia do params.yaml
    # tem de casar a equivalencia por instancia.
    gold = pd.DataFrame([[1, "programa", "levar", "dignidade"]],
                        columns=["post_id", "sujeito_no", "verbo", "objeto_no"])
    ext = pd.DataFrame([[1, "morar bem", "levar", "dignidade"]],
                       columns=["post_id", "sujeito_no", "verbo", "objeto_no"])
    eq = [{"campo": "sujeito", "extraida": "morar bem", "gold": "programa", "criterio": "generoso", "post_id": 1}]
    assert int(av.casar_triplas(gold, ext, eq).match_generoso.sum()) == 1


def test_resumo_avaliacao():
    gold = _t([("1", "a", "ver", "b"), ("1", "c", "ver", "d")])
    ext = _t([("1", "a", "ver", "b"), ("1", "x", "ver", "y"), ("1", "z", "ver", "w")])
    r = av.resumo_avaliacao(av.casar_triplas(gold, ext, [])).set_index("criterio")
    assert r.loc["generoso", "n_gold"] == 2 and r.loc["generoso", "n_extraidas"] == 3
    assert r.loc["generoso", "recall"] == 50.0 and r.loc["generoso", "precisao"] == 33.3


def test_resumo_avaliacao_sobrevive_a_csv_roundtrip(tmp_path):
    # O "_detalhe.csv" recarregado do disco traz NaN no lugar da celula vazia (sem par);
    # NaN nao pode contar como par.
    gold = _t([("1", "a", "ver", "b"), ("1", "c", "ver", "d")])
    ext = _t([("1", "a", "ver", "b")])
    path = tmp_path / "detalhe.csv"
    av.casar_triplas(gold, ext, []).to_csv(path, index=False)
    recarregado = pd.read_csv(path)
    assert recarregado["extraida_verbo"].isna().any()   # a celula vazia virou NaN
    r = av.resumo_avaliacao(recarregado).set_index("criterio")
    assert r.loc["generoso", "n_gold"] == 2
    assert r.loc["generoso", "n_extraidas"] == 1


def test_visao_da_rede_descarta_triplas_com_flag_de_risco():
    extraidas = pd.DataFrame({
        "post_id": ["1", "1", "1", "1"],
        "sujeito_no": ["a", "b", "c", "d"],
        "verbo": ["v", "v", "v", "v"],
        "objeto_no": ["x", "y", "z", "w"],
        "objeto_via_fallback": ["False", "True", "False", "False"],
        "no_generico_sujeito": ["False", "False", "True", "False"],
        "sujeitos_multiplos": ["False", "False", "False", "False"],
    })
    saida = av.visao_da_rede(extraidas, ["objeto_via_fallback", "no_generico_sujeito", "sujeitos_multiplos"])
    assert list(saida["sujeito_no"]) == ["a", "d"]
    assert list(extraidas["sujeito_no"]) == ["a", "b", "c", "d"]  # entrada intacta


def test_visao_da_rede_ignora_flag_que_nao_existe_na_tabela():
    extraidas = pd.DataFrame({"post_id": ["1"], "sujeito_no": ["a"], "verbo": ["v"], "objeto_no": ["x"]})
    assert len(av.visao_da_rede(extraidas, ["objeto_via_fallback"])) == 1


def _detalhe_fake():
    # post a: 2 gold, 2 extraídas, 2 matches; post b: 2 gold, 3 extraídas, 1 match; post c: 1 gold, 0 extraídas
    colunas = av.COLUNAS_DETALHE
    linhas = [
        ["a", "x", "v", "y", "x", "v", "y", True, True], ["a", "x", "v", "z", "x", "v", "z", True, True],
        ["b", "x", "v", "y", "x", "v", "y", True, True], ["b", "x", "v", "w", "", "", "", False, False],
        ["b", "", "", "", "q", "v", "r", False, False], ["b", "", "", "", "s", "v", "t", False, False],
        ["c", "x", "v", "k", "", "", "", False, False],
    ]
    return pd.DataFrame(linhas, columns=colunas)


def test_intervalo_f1_por_post_contem_o_valor_observado_e_e_deterministico():
    det = _detalhe_fake()
    obs = av.resumo_avaliacao(det).set_index("criterio").loc["generoso", "f1"]
    a = av.intervalo_f1_por_post(det, "generoso", n_boot=500, seed=1)
    b = av.intervalo_f1_por_post(det, "generoso", n_boot=500, seed=1)
    assert a == b
    assert a["f1_ic_inf"] <= obs <= a["f1_ic_sup"]
    assert 0 <= a["f1_ic_inf"] <= a["f1_ic_sup"] <= 100


def test_intervalo_f1_por_post_sem_variacao_entre_posts_e_um_ponto():
    linhas = [[f"p{i}", "x", "v", "y", "x", "v", "y", True, True] for i in range(6)]
    det = pd.DataFrame(linhas, columns=av.COLUNAS_DETALHE)
    ic = av.intervalo_f1_por_post(det, "estrito", n_boot=200, seed=0)
    assert ic["f1_ic_inf"] == ic["f1_ic_sup"] == 100.0


def _detalhe_exemplo():
    return pd.DataFrame([
        {"post_id": "1", "gold_sujeito": "nós", "gold_verbo": "entregar", "gold_objeto": "obra",
         "extraida_sujeito": "nós", "extraida_verbo": "entregar", "extraida_objeto": "obra", "match_estrito": True, "match_generoso": True},
        {"post_id": "2", "gold_sujeito": "nós", "gold_verbo": "contar", "gold_objeto": "apoio",
         "extraida_sujeito": "", "extraida_verbo": "", "extraida_objeto": "", "match_estrito": False, "match_generoso": False},
        {"post_id": "2", "gold_sujeito": "", "gold_verbo": "", "gold_objeto": "",
         "extraida_sujeito": "governo", "extraida_verbo": "fazer", "extraida_objeto": "coisa", "match_estrito": False, "match_generoso": False},
    ])


def test_classificar_erro_falsos_negativos_e_positivos():
    d = _detalhe_exemplo()
    extraidas = pd.DataFrame([{"post_id": "2", "sujeito_no": "governo", "verbo": "fazer", "objeto_no": "coisa",
                               "objeto_via_fallback": "True"}])
    c = av.classificar_erro(d, extraidas)
    assert list(c.categoria) == ["regencia", "fallback_objeto"]
    assert list(c.tipo_erro) == ["falso_negativo", "falso_positivo"]


def test_comparar_versoes_pareado_detecta_ganho_e_ignora_empate():
    def det(matches_por_post):
        linhas = []
        for pid, k in matches_por_post.items():
            for i in range(3):  # 3 gold e 3 extraídas por post
                ok = i < k
                linhas.append({"post_id": pid, "gold_verbo": "x", "extraida_verbo": "x", "match_generoso": ok, "match_estrito": ok})
        return pd.DataFrame(linhas)
    a = det({str(i): 1 for i in range(40)})
    b = det({str(i): 2 for i in range(40)})
    r = av.comparar_versoes(a, b, n_boot=500, seed=1)
    assert r["dif_f1"] > 0 and r["ic_inf"] > 0 and r["p_bilateral"] < 0.05
    r0 = av.comparar_versoes(a, a, n_boot=500, seed=1)
    assert r0["dif_f1"] == 0 and r0["p_bilateral"] == 1.0


def test_rotular_extraidas_consome_pares_duplicados_na_ordem():
    gold = pd.DataFrame([{"post_id": "a", "sujeito_no": "governo", "verbo": "entregar", "objeto_no": "escola"}])
    certa = {"post_id": "a", "sujeito_no": "governo", "verbo": "entregar", "objeto_no": "escola"}
    trocada = {"post_id": "a", "sujeito_no": "escola", "verbo": "entregar", "objeto_no": "governo"}
    extr = pd.DataFrame([certa, certa, trocada])
    assert av.rotular_extraidas(gold, extr, []).tolist() == [True, False, False]


