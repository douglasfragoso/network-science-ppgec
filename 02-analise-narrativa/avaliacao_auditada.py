"""F1 pelo julgamento auditado: cada tripla vale pelo veredito, nao pela grafia do no.

Certas = ``correta`` + ``no_diferente`` (relacao certa, no escrito de outra forma); ``duvidosa`` e ``errada`` contam
como erro. Precision por tripla; recall por relacao do gabarito, achada pelo pareamento automatico ou por uma tripla
``no_diferente`` do mesmo post e verbo. Tripla sem veredito: ``correta`` se pareia com o gabarito; senao fica
``pendente``, conta como erro e vai para a lista a julgar, entao o F1 e um piso enquanto houver pendentes.

Uso: python avaliacao_auditada.py <nome>=<triplas_finais.csv> [<nome>=<csv> ...] [--posts-da-medida] [--pendentes <csv>]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

import avaliacao_svo as av

RAIZ = Path(__file__).resolve().parent
GABARITO = RAIZ / "data" / "gabaritos" / "amostra_rede"
C = ["post_id", "sujeito_no", "verbo", "objeto_no"]
CERTOS = ("correta", "no_diferente")


def _ler(caminho) -> pd.DataFrame:
    return pd.read_csv(caminho, dtype=str, keep_default_na=False)


def carregar_vereditos(pasta: Path = GABARITO) -> dict:
    """``{(post_id, sujeito_no, verbo, objeto_no): veredito}`` de ``vereditos.csv`` e ``vereditos_novos.csv``."""
    v = pd.concat([_ler(p)[[*C, "veredito"]] for p in (pasta / "vereditos.csv", pasta / "vereditos_novos.csv")
                   if p.exists()]).drop_duplicates()
    repetidas = v[v.duplicated(C, keep=False)]
    if len(repetidas):
        raise ValueError(f"tripla com vereditos diferentes:\n{repetidas.to_string(index=False)}")
    return dict(zip(v[C].itertuples(index=False, name=None), v["veredito"]))


def medir(gold: pd.DataFrame, extraidas: pd.DataFrame, vereditos: dict, equivalencias: list) -> tuple:
    """``(por_post, triplas)``: contagens por post (triplas, certas, gold, achadas, pendentes) e as triplas com
    a coluna ``veredito``. Tripla de post sem relacao no gabarito entra na precision."""
    gold = gold[gold["verbo"].fillna("") != ""]
    t = extraidas.reset_index(drop=True).copy()
    pareia = av.rotular_extraidas(gold, t[C], equivalencias).to_numpy(dtype=bool)
    t["veredito"] = [vereditos.get(k, "correta" if p else "pendente")
                     for k, p in zip(t[C].itertuples(index=False, name=None), pareia)]
    d = av.casar_triplas(gold, t[C], equivalencias)
    d = d[d["gold_verbo"].fillna("") != ""]
    achou = d["match_generoso"].astype(bool)
    achadas = achou.groupby(d["post_id"]).sum()
    livres = d[~achou].groupby(["post_id", "gold_verbo"]).size().to_dict()
    for r in t[~pareia & t["veredito"].isin(CERTOS)].itertuples():
        if livres.get((r.post_id, r.verbo), 0):
            livres[r.post_id, r.verbo] -= 1
            achadas[r.post_id] += 1
    por_post = pd.DataFrame({
        "triplas": t.groupby("post_id").size(), "certas": t[t["veredito"].isin(CERTOS)].groupby("post_id").size(),
        "gold": gold.groupby("post_id").size(), "achadas": achadas,
        "pendentes": t[t["veredito"] == "pendente"].groupby("post_id").size()}).fillna(0).astype(int)
    return por_post, t


def _f1(m: np.ndarray) -> float:
    triplas, certas, gold, achadas = m.sum(axis=0)
    p, r = certas / max(triplas, 1), achadas / max(gold, 1)
    return 200 * p * r / (p + r) if p + r else 0.0


def resumo(por_post: pd.DataFrame, reamostras: int = 2000, semente: int = 42) -> dict:
    """Totais, P, R e F1, com IC 95% do F1 por reamostragem de posts."""
    m = por_post[["triplas", "certas", "gold", "achadas"]].to_numpy()
    s, rng = por_post.sum(), np.random.default_rng(semente)
    inf, sup = np.percentile([_f1(m[rng.integers(0, len(m), len(m))]) for _ in range(reamostras)], [2.5, 97.5])
    return {"gabarito": int(s.gold), "extraidas": int(s.triplas), "certas": int(s.certas),
            "erradas": int(s.triplas - s.certas), "perdidas": int(s.gold - s.achadas), "pendentes": int(s.pendentes),
            "P": round(100 * s.certas / max(s.triplas, 1), 1), "R": round(100 * s.achadas / max(s.gold, 1), 1),
            "F1": round(_f1(m), 1), "ic_inf": round(inf, 1), "ic_sup": round(sup, 1)}


def diferenca(a: pd.DataFrame, b: pd.DataFrame, reamostras: int = 2000, semente: int = 42) -> dict:
    """F1 de ``b`` menos o de ``a``, com IC 95% por reamostragem pareada de posts."""
    cols, posts = ["triplas", "certas", "gold", "achadas"], a.index.union(b.index)
    A, B = (x.reindex(posts, fill_value=0)[cols].to_numpy() for x in (a, b))
    rng = np.random.default_rng(semente)
    sorteios = (rng.integers(0, len(posts), len(posts)) for _ in range(reamostras))
    inf, sup = np.percentile([_f1(B[i]) - _f1(A[i]) for i in sorteios], [2.5, 97.5])
    return {"dif_f1": round(float(_f1(B) - _f1(A)), 1), "ic_inf": round(float(inf), 1), "ic_sup": round(float(sup), 1)}


def main(argv=None) -> pd.DataFrame:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("versoes", nargs="+", help="nome=caminho do triplas_finais.csv")
    ap.add_argument("--posts-da-medida", action="store_true", help="tira os de extracao_llm.posts_fora_da_medida")
    ap.add_argument("--pendentes", help="grava as triplas sem veredito, sem dizer a versao")
    a = ap.parse_args(argv)
    params = yaml.safe_load((RAIZ / "configs" / "params.yaml").read_text(encoding="utf-8"))
    fora = params["extracao_llm"]["posts_fora_da_medida"] if a.posts_da_medida else []
    gold, vereditos = _ler(GABARITO / "gold.csv"), carregar_vereditos()
    medidas, linhas, falta = {}, [], []
    for versao in a.versoes:
        nome, caminho = versao.split("=", 1)
        t = _ler(caminho)
        if "juiz_aprova" in t:
            t = t[t["juiz_aprova"].str.lower() == "true"]
        medidas[nome], t = medir(gold[~gold["post_id"].isin(fora)], t[~t["post_id"].isin(fora)], vereditos,
                                 params["avaliacao"]["equivalencias"])
        linhas.append({"versao": nome, **resumo(medidas[nome])})
        falta.append(t[t["veredito"] == "pendente"])
    tabela = pd.DataFrame(linhas)
    print(tabela.to_string(index=False))
    base, *outras = medidas
    for nome in outras:
        print(f"{nome} - {base}:", diferenca(medidas[base], medidas[nome]))
    if a.pendentes:
        d = pd.concat(falta).drop_duplicates(C).sort_values(C)
        d[[c for c in (*C, "sentenca") if c in d]].to_csv(a.pendentes, index=False, encoding="utf-8")
        print(f"{len(d)} triplas sem veredito em {a.pendentes}")
    return tabela


if __name__ == "__main__":
    main()
