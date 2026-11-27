"""Prompts: exemplos fora da medida, juiz equilibrado, sem frase repetida e o campo da 2a recaptura."""
import sys
from pathlib import Path

import pandas as pd
import yaml

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
import extracao as rc  # noqa: E402

PROMPTS = rc.carregar_prompts(RAIZ / "configs" / "prompts")


def test_exemplo_tirado_da_amostra_fica_fora_da_medida():
    fora = {str(x) for x in yaml.safe_load((RAIZ / "configs" / "params.yaml").read_text(encoding="utf-8"))
            ["extracao_llm"]["posts_fora_da_medida"]}
    posts = pd.concat([pd.read_csv(p, dtype=str, keep_default_na=False)
                       for p in (RAIZ / "data" / "gabaritos").glob("*/posts.csv")])
    faltam = []
    for etapa, b in PROMPTS.items():
        for i, e in enumerate(b["exemplos"], 1):
            donos = set(posts.loc[posts["message"].str.contains(e["sentenca"], regex=False), "post_id"])
            if donos - fora:
                faltam.append((etapa, i, sorted(donos - fora)))
    assert not faltam, f"exemplos de posts da amostra fora de posts_fora_da_medida: {faltam}"


def test_juiz_tem_pass_e_fail_equilibrados():
    resp = [e["resposta"] for e in PROMPTS["juiz"]["exemplos"]]
    n_pass = sum(r.startswith("PASS") for r in resp)
    assert abs(n_pass - (len(resp) - n_pass)) <= 2


def test_frase_repetida_so_como_par_de_contraste():
    # a mesma frase so volta no juiz, com uma tripla PASS e outra FAIL; nas outras etapas, nenhuma repete
    for etapa, b in PROMPTS.items():
        por_frase = {}
        for e in b["exemplos"]:
            por_frase.setdefault(e["sentenca"], []).append(e["resposta"].split(":")[0].strip())
        for frase, resp in por_frase.items():
            if len(resp) > 1:
                assert etapa == "juiz" and sorted(resp) == ["FAIL", "PASS"], (etapa, frase[:60])


def test_recaptura_tem_o_campo_reprovadas():
    assert "{reprovadas}" in PROMPTS["recaptura"]["entrada"]
    assert all(e.get("reprovadas") for e in PROMPTS["recaptura"]["exemplos"])
