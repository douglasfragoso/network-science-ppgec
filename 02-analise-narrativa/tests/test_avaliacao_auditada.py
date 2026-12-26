import sys
from pathlib import Path

import pandas as pd
import pytest
import yaml

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
import avaliacao_auditada as aa  # noqa: E402

EQ = yaml.safe_load((RAIZ / "configs" / "params.yaml").read_text(encoding="utf-8"))["avaliacao"]["equivalencias"]


def _t(*linhas):
    return pd.DataFrame(linhas, columns=aa.C)


@pytest.mark.parametrize("versao,publicada", [("SVO + regras", "SVO com regras"), ("SVO + LLM", "SVO + LLM")])
def test_reproduz_os_numeros_publicados(versao, publicada):
    v = aa._ler(aa.GABARITO / "vereditos.csv")
    esperado = aa._ler(aa.GABARITO / "versoes.csv").set_index("versao").loc[publicada]
    por_post, _ = aa.medir(aa._ler(aa.GABARITO / "gold.csv"), v[v["versao"] == versao], aa.carregar_vereditos(), EQ)
    r = aa.resumo(por_post, reamostras=20)
    assert {k: float(r[k]) for k in ("gabarito", "extraidas", "certas", "erradas", "perdidas", "P", "R", "F1")} == \
           {k: float(esperado[k]) for k in ("gabarito", "extraidas", "certas", "erradas", "perdidas", "P", "R", "F1")}
    assert r["pendentes"] == 0


def test_no_diferente_acha_a_relacao_do_mesmo_verbo_uma_vez_so():
    gold = _t(("p", "governo", "entregar", "escola"))
    ext = _t(("p", "governo do estado", "entregar", "escola"), ("p", "gestão", "entregar", "escola"))
    r = aa.resumo(aa.medir(gold, ext, {k: "no_diferente" for k in ext.itertuples(index=False, name=None)}, [])[0], 10)
    assert (r["certas"], r["perdidas"], r["R"]) == (2, 0, 100.0)


def test_sem_veredito_pareada_e_certa_e_a_outra_fica_pendente_como_erro():
    gold = _t(("p", "nós", "entregar", "escola"))
    por_post, t = aa.medir(gold, _t(("p", "nós", "entregar", "escola"), ("p", "nós", "ver", "obra")), {}, [])
    assert t["veredito"].tolist() == ["correta", "pendente"]
    assert aa.resumo(por_post, 10)["P"] == 50.0


def test_tripla_de_post_sem_relacao_no_gabarito_conta_na_precision():
    por_post, _ = aa.medir(_t(("p", "nós", "entregar", "escola")),
                           _t(("p", "nós", "entregar", "escola"), ("q", "nós", "ver", "obra")), {}, [])
    assert aa.resumo(por_post, 10)["erradas"] == 1


def test_vereditos_diferentes_para_a_mesma_tripla_param(tmp_path):
    linha = _t(("p", "nós", "ver", "obra"))
    linha.assign(veredito="correta").to_csv(tmp_path / "vereditos.csv", index=False)
    linha.assign(veredito="errada").to_csv(tmp_path / "vereditos_novos.csv", index=False)
    with pytest.raises(ValueError, match="vereditos diferentes"):
        aa.carregar_vereditos(tmp_path)
