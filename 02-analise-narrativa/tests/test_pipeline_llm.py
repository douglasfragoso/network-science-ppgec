import types

import pandas as pd

import pipeline_llm as pb


def test_recaptura_toda_fora_das_regras_fica_vazia_com_as_colunas():
    # `quem`/`isso` sao nos genericos: regras_da_rede tira tudo; o filtro seguinte nao pode virar rec[[]] (0x0)
    rec = pd.DataFrame([{"post_id": "p1", "sujeito_no": "quem", "verbo": "fazer", "objeto_no": "isso",
                         "sentenca": "Quem faz isso."}])
    rede = pd.DataFrame(columns=pb.C)
    r = pb._filtrar_recaptura(types.SimpleNamespace(ajustes=False), rec, rede, nlp=None, contados=[])
    assert r.empty and list(r.columns) == list(rec.columns)


def test_ler_argumentos_aplica_os_padroes_da_configuracao():
    # o notebook 02 chama ler_argumentos(lista); os padroes vem de params.extracao_llm, como na linha de comando
    a, CFG = pb.ler_argumentos(["--saida", "x"])
    padrao = pb.especificacao_padrao(CFG)
    assert a.juiz == (CFG.get("juiz") or padrao) and a.extrator == (CFG.get("extrator") or padrao)
    assert a.ajustes == bool(CFG.get("ajustes")) and a.corretor == bool(CFG.get("corretor"))


def test_etapa_recaptura_reusada_guarda_no_estado_sem_colunas_do_juiz(tmp_path):
    # --reusar-recaptura: a etapa le o CSV, tira as colunas do juiz e devolve a chave "rec" no dicionario
    arq = tmp_path / "rec.csv"
    pd.DataFrame([{"post_id": "p1", "sujeito_no": "gestora", "verbo": "visitar", "objeto_no": "escola",
                   "sentenca": "A gestora visitou a escola.", "origem": "recaptura", "juiz_aprova": "True"}]
                 ).to_csv(arq, index=False)
    a = types.SimpleNamespace(reusar_recaptura=str(arq), ajustes=False)
    e = {"a": a, "fila": pd.DataFrame(), "prompts": None, "nlp": None, "ids": {"p1"},
         "rede": pd.DataFrame(columns=pb.C), "contados": [], "t0": 0.0}
    e = pb.etapa_recaptura(e)
    assert len(e["rec"]) == 1
    assert not any(c.startswith("juiz_") for c in e["rec"].columns)
    assert "segundos_recaptura" in e


def test_modo_e_modelo_montam_a_especificacao():
    assert pb.especificacao_padrao({"modo": "local", "modelo": "qwen3:8b"}) == "ollama:qwen3:8b"
    assert pb.especificacao_padrao({"modo": "nuvem", "modelo": "gemma4:31b@think"}) == "nuvem:gemma4:31b@think"
    try:
        pb.especificacao_padrao({"modo": "outro", "modelo": "x"})
        raise AssertionError("modo invalido deveria falhar")
    except ValueError:
        pass


def test_testar_modelo_dispensa_saida():
    a, _ = pb.ler_argumentos(["--testar-modelo", "ollama:qwen3:8b"])
    assert a.testar_modelo == "ollama:qwen3:8b" and a.saida is None


import pytest  # noqa: E402

import extracao as rc  # noqa: E402

FRASE = "Participar da festa foi lindo e entregamos a escola."


def _sent():
    return pd.DataFrame([
        {"sentenca_id": "p1_001", "post_id": "p1", "ordem": 1, "texto": FRASE, "texto_anterior": "",
         "triplas_svo": [], "verbos_alvo": ["entregar", "participar"], "formas_alvo": ["Participar", "entregamos"],
         "motivo": "a"},
        {"sentenca_id": "p1_002", "post_id": "p1", "ordem": 2, "texto": "Visitamos a obra.", "texto_anterior": FRASE,
         "triplas_svo": [], "verbos_alvo": ["visitar"], "formas_alvo": ["Visitamos"], "motivo": "a"},
    ])


def _todas():
    return pd.DataFrame([
        {"post_id": "p1", "sujeito_no": "nós", "verbo": "entregar", "objeto_no": "escola", "sentenca": FRASE,
         "origem": "recaptura", "juiz_aprova": True, "juiz_motivo": ""},
        {"post_id": "p1", "sujeito_no": "festa", "verbo": "participar", "objeto_no": "lindo", "sentenca": FRASE,
         "origem": "recaptura", "juiz_aprova": False, "juiz_motivo": "lindo é predicativo"},
        {"post_id": "p1", "sujeito_no": "nós", "verbo": "visitar", "objeto_no": "obra", "sentenca": "Visitamos a obra.",
         "origem": "extrator", "juiz_aprova": True, "juiz_motivo": ""},
    ])


def test_fila_da_segunda_recaptura_so_verbos_sem_tripla_aprovada():
    f = rc.fila_da_segunda_recaptura(_sent(), _todas())
    assert f["sentenca_id"].tolist() == ["p1_001"]                       # a 2a sentenca ja esta coberta
    linha = f.iloc[0]
    assert linha["verbos_alvo"] == ["participar"] and linha["formas_alvo"] == ["participar"]
    assert linha["triplas_svo"] == [("nós", "entregar", "escola")]
    assert linha["reprovadas"] == "(festa; participar; lindo): lindo é predicativo"


class _Chat:
    paralelo = 1

    def __init__(self, resposta):
        self.resposta, self.vistos = resposta, []

    def chat(self, msgs, max_novos=0):
        self.vistos.append(msgs)
        return self.resposta


@pytest.fixture(scope="module")
def nlp():
    import svo_utils as su
    return su.carregar_modelo()


def _estado(ligada, juiz):
    a = types.SimpleNamespace(segunda_recaptura=ligada, extrator="falso", paralelo=1, think=None, ajustes=False,
                              ajuste_no_longo=False)
    bloco = {"instrucao": "I", "entrada": "{sentenca} {verbos} {ja_extraidas} {reprovadas}", "exemplos": []}
    juiz_bloco = {"instrucao": "J", "entrada": "{sentenca} ({sujeito_no}; {verbo}; {objeto_no})", "exemplos": []}
    return {"a": a, "sent": _sent(), "todas": _todas(), "prompts": {"recaptura": bloco, "juiz": juiz_bloco},
            "rede": pd.DataFrame(columns=pb.C), "contados": [], "juiz": juiz, "tem_gold": False}


def test_etapa_segunda_recaptura_nao_repete_tripla_aprovada(monkeypatch, nlp):
    extrator = _Chat("(nós; entregar; escola)\n(eu; participar; festa)")
    monkeypatch.setattr(pb.lc, "chat_da_especificacao", lambda *a, **k: extrator)
    juiz = _Chat("PASS")
    e = pb.etapa_segunda_recaptura({**_estado(True, juiz), "nlp": nlp})
    novas = e["todas"][e["todas"]["origem"] == "recaptura2"]
    assert len(extrator.vistos) == 1                                     # uma chamada por sentenca da fila
    assert list(zip(novas.sujeito_no, novas.verbo, novas.objeto_no)) == [("eu", "participar", "festa")]
    assert novas["juiz_aprova"].all() and len(juiz.vistos) == 1
    assert "lindo é predicativo" in extrator.vistos[0][-1]["content"]


def test_segunda_recaptura_desligada_nao_chama_o_llm(monkeypatch):
    monkeypatch.setattr(pb.lc, "chat_da_especificacao", lambda *a, **k: pytest.fail("nao deveria chamar"))
    e = pb.etapa_segunda_recaptura({**_estado(False, None), "nlp": None})
    assert len(e["todas"]) == 3 and e["fila2"].empty


def test_csvs_do_juiz_e_finais_trazem_os_metadados_do_post_em_todas_as_origens(monkeypatch, tmp_path):
    juiz = _Chat("PASS")
    monkeypatch.setattr(pb.lc, "chat_da_especificacao", lambda *a, **k: juiz)
    meta = {"governador": "Raquel Lyra", "uf": "PE", "data": "2023-01-24 01:26:00", "ano_mes": "2023-01"}
    todas = _todas().drop(columns=["origem", "juiz_aprova", "juiz_motivo"])
    e = _estado(True, juiz)
    e["a"].juiz = "falso"
    e.update(rede=todas.iloc[[2]].assign(**meta), rec=todas.iloc[:2], saida=tmp_path, gold=None, G_CFG={},
             posts=pd.DataFrame([{"post_id": "p1", **meta}]))
    e = pb.etapa_juiz(e)
    # o corretor e a 2a recaptura acrescentam linhas sem metadados depois do juiz
    e["todas"] = pd.concat([e["todas"], todas.iloc[[0]].assign(origem="correcao", juiz_aprova=True)], ignore_index=True)
    pb.etapa_final(e)
    for nome, n in (("triplas_julgadas.csv", 3), ("triplas_finais.csv", 4)):
        t = pd.read_csv(tmp_path / nome, dtype=str)
        assert len(t) == n
        for coluna, valor in meta.items():
            assert t[coluna].tolist() == [valor] * n, (nome, coluna)
