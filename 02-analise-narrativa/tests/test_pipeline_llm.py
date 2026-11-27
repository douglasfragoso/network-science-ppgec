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
