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


# ---------------------------------------------------------------- menos chamadas

def test_corretor_pula_motivo_sem_conserto(monkeypatch, tmp_path):
    corretor = _Chat("DESCARTAR")
    monkeypatch.setattr(pb.lc, "chat_da_especificacao", lambda *a, **k: corretor)
    todas = _todas()
    todas["juiz_aprova"] = [False, False, True]
    todas["juiz_motivo"] = ["'x' é locução.", "sujeito trocado", ""]
    a = types.SimpleNamespace(corretor_modelo=None, extrator="falso", paralelo=1, think=None, ajuste_no_longo=False)
    prompts = {"corretor": {"instrucao": "C", "entrada": "{sentenca} {motivo}", "exemplos": []}, "juiz": None}

    def corrigir(ignora):
        corretor.vistos.clear()
        return pb._corrigir(a, todas.copy(), _sent(), todas[todas.juiz_aprova], None, prompts, None, [], None, [],
                            tmp_path, ignora)

    depois, correcao = corrigir(["locução"])
    assert len(corretor.vistos) == 1 and "sujeito trocado" in corretor.vistos[0][-1]["content"]
    assert correcao["puladas"] == 1 and correcao["reprovadas"] == 1
    assert depois["juiz_aprova"].tolist() == [False, False, True]       # a pulada continua reprovada
    assert corrigir([])[1]["puladas"] == 0 and len(corretor.vistos) == 2
    assert corrigir(["locução", "trocado"])[1] == {"puladas": 2} and not corretor.vistos


def _estado_do_juiz(juiz, monkeypatch, tmp_path, na_recaptura, n_svo=1):
    monkeypatch.setattr(pb.lc, "chat_da_especificacao", lambda *a, **k: juiz)
    triplas = _todas().drop(columns=["origem", "juiz_aprova", "juiz_motivo"])
    e = _estado(True, juiz)
    e["a"].juiz = "falso"
    e.update(rede=triplas.iloc[[2]].iloc[:n_svo], rec=triplas.iloc[:2], saida=tmp_path, gold=None,
             posts=pd.DataFrame([{"post_id": "p1"}]), CFG={"juiz_na_recaptura": na_recaptura})
    return pb.etapa_juiz(e)["todas"]


def test_juiz_so_nas_triplas_do_svo(monkeypatch, tmp_path):
    juiz = _Chat("FAIL: motivo")
    t = _estado_do_juiz(juiz, monkeypatch, tmp_path, False)
    assert len(juiz.vistos) == 1 and "visitar" in juiz.vistos[0][-1]["content"]
    assert t["origem"].tolist() == ["extrator", "recaptura", "recaptura"]
    assert t["juiz_aprova"].tolist() == [False, True, True]
    assert t["juiz_motivo"].tolist() == ["motivo", "", ""]
    assert t["juiz_resposta"].tolist() == ["FAIL: motivo", "sem juiz", "sem juiz"]


def test_juiz_sem_triplas_do_svo(monkeypatch, tmp_path):
    juiz = _Chat("PASS")
    t = _estado_do_juiz(juiz, monkeypatch, tmp_path, False, n_svo=0)
    assert not juiz.vistos and len(t) == 2 and t["juiz_aprova"].all()
    assert {"juiz_aprova", "juiz_motivo", "juiz_resposta"} <= set(t.columns)


def test_juiz_na_recaptura_ligado_mantem_a_mensagem_das_triplas_do_svo(monkeypatch, tmp_path):
    ligado, desligado = _Chat("FAIL: motivo"), _Chat("FAIL: motivo")
    t = _estado_do_juiz(ligado, monkeypatch, tmp_path, True)
    _estado_do_juiz(desligado, monkeypatch, tmp_path, False)
    assert len(ligado.vistos) == 3 and not t["juiz_aprova"].any()
    assert desligado.vistos == ligado.vistos[:1]          # o cache de uma forma serve a outra


def test_segunda_recaptura_sem_juiz(monkeypatch, nlp):
    for na_segunda, chamadas in ((False, 0), (True, 1)):
        extrator, juiz = _Chat("(eu; participar; festa)"), _Chat("PASS")
        monkeypatch.setattr(pb.lc, "chat_da_especificacao", lambda *a, **k: extrator)
        e = pb.etapa_segunda_recaptura({**_estado(True, juiz), "nlp": nlp,
                                        "CFG": {"juiz_na_recaptura": True, "juiz_na_segunda_recaptura": na_segunda}})
        nova = e["todas"].iloc[-1]
        assert len(juiz.vistos) == chamadas and nova["origem"] == "recaptura2" and nova["objeto_no"] == "festa"
        assert bool(nova["juiz_aprova"]) and nova["juiz_motivo"] == ""
        assert nova["juiz_resposta"] == ("PASS" if na_segunda else "sem juiz")


def test_linha_de_comando_vence_o_params(monkeypatch):
    ler = pb.yaml.safe_load
    for no_params in (True, False):
        def com_opcao(texto, v=no_params):
            p = ler(texto)
            p["extracao_llm"]["juiz_na_recaptura"] = v
            return p
        monkeypatch.setattr(pb.yaml, "safe_load", com_opcao)
        assert pb.ler_argumentos(["--saida", "x"])[1]["juiz_na_recaptura"] is no_params
        assert pb.ler_argumentos(["--saida", "x", "--juiz-na-recaptura"])[1]["juiz_na_recaptura"] is True
        assert pb.ler_argumentos(["--saida", "x", "--no-juiz-na-recaptura"])[1]["juiz_na_recaptura"] is False


@pytest.mark.parametrize("opcao", ["juiz_na_recaptura", "juiz_na_segunda_recaptura", "conferir_corrigidas"])
def test_opcao_do_juiz_que_nao_e_booleana_falha(monkeypatch, opcao):
    ler = pb.yaml.safe_load

    def errada(texto):
        p = ler(texto)
        p["extracao_llm"][opcao] = "nao"
        return p
    monkeypatch.setattr(pb.yaml, "safe_load", errada)
    with pytest.raises(ValueError, match=opcao):
        pb.ler_argumentos(["--saida", "x"])


BLOCO_JUIZ = {"instrucao": "J", "entrada": "{sentenca} ({sujeito_no}; {verbo}; {objeto_no})", "exemplos": []}
BLOCO_CORRETOR = {"instrucao": "C", "entrada": "{sentenca} {motivo}", "exemplos": []}


def _corrigir(resposta, nlp, conferir, juiz, ja=()):
    corretor = _Chat(resposta)
    ruim = pd.DataFrame([{"post_id": "p1", "sujeito_no": "festa", "verbo": "participar", "objeto_no": "lindo",
                          "sentenca": FRASE, "origem": "recaptura", "juiz_motivo": "lindo é predicativo"}])
    r = rc.corrigir_reprovadas(corretor, juiz, ruim, BLOCO_CORRETOR, BLOCO_JUIZ, nlp, set(ja), conferir=conferir)
    return corretor, r


def test_corrigida_sem_conferencia_entra_numa_chamada_so(nlp):
    juiz = _Chat("FAIL: nao")
    corretor, r = _corrigir("(eu; participar; festa)", nlp, False, juiz)
    assert len(corretor.vistos) == 1 and not juiz.vistos and len(r) == 1
    assert r.loc[0, "acao"] == "corrigida" and bool(r.loc[0, "juiz_aprova"]) and r.loc[0, "juiz_resposta"] == "sem juiz"
    corretor, r = _corrigir("(eu; participar; festa)", nlp, True, juiz)
    assert len(corretor.vistos) == 2 and juiz.vistos and not r["juiz_aprova"].any()


@pytest.mark.parametrize("resposta,ja,acao", [
    ("(festa; participar; lindo)", (), "igual"),
    ("(eu; participar; festa)", [("p1", "eu", "participar", "festa")], "duplicada"),
    ("(nós; entregar; escola)", (), "verbo_diferente"),
    ("DESCARTAR", (), "descartar")])
def test_sem_conferencia_as_regras_automaticas_continuam(nlp, resposta, ja, acao):
    _, r = _corrigir(resposta, nlp, False, None, ja)
    assert r["acao"].tolist() == [acao] and not r["juiz_aprova"].any()


class _LLM:
    """Responde pela etapa, reconhecida pela instrucao do prompt; guarda a ordem das chamadas."""
    paralelo = 1

    def __init__(self, **respostas):
        self.respostas, self.etapas = respostas, []

    def chat(self, msgs, max_novos=0):
        self.etapas.append(msgs[0]["content"])
        return self.respostas[msgs[0]["content"]]


def _rodar(monkeypatch, tmp_path, nlp, llm, texto, triplas=(), **opcoes):
    monkeypatch.setattr(pb.lc, "chat_da_especificacao", lambda *a, **k: llm)
    monkeypatch.setenv("OLLAMA_CACHE", str(tmp_path / "cache.jsonl"))
    a, CFG = pb.ler_argumentos(["--saida", str(tmp_path), "--recaptura-local", ""])
    CFG.update(opcoes)
    params = pb.yaml.safe_load((pb.RAIZ / "configs" / "params.yaml").read_text(encoding="utf-8"))
    bloco = {"instrucao": "recaptura", "entrada": "{sentenca} {verbos} {ja_extraidas} {reprovadas}", "exemplos": []}
    prompts = {"recaptura": bloco, "juiz": {**BLOCO_JUIZ, "instrucao": "juiz"},
               "corretor": {**BLOCO_CORRETOR, "instrucao": "corretor"}}
    posts = pd.DataFrame([{"post_id": "p1", "message": texto, "governador": "Raquel Lyra", "uf": "PE",
                           "data": "2023-01-24", "ano_mes": "2023-01"}])
    trip = pd.DataFrame(list(triplas), columns=[*pb.C, "sentenca"])
    return pb.rodar(a, CFG, params, prompts, nlp, trip, posts, None)


@pytest.mark.parametrize("texto,llm", [
    ("Bom dia!", {}),                                                                 # nem fila
    ("Entregamos a escola.", {"recaptura": "NENHUMA"}),                               # fila sem tripla
    ("Entregamos a escola.", {"recaptura": "(nós; entregar; escola)", "juiz": "PASS"})])   # sem reprovada
@pytest.mark.parametrize("ligado", [True, False])
def test_rodada_sem_tripla_ou_sem_reprovada_termina(monkeypatch, tmp_path, nlp, texto, llm, ligado):
    r = _rodar(monkeypatch, tmp_path, nlp, _LLM(**llm), texto, juiz_na_recaptura=ligado)
    finais = pd.read_csv(tmp_path / "triplas_finais.csv")
    rede = pd.read_csv(tmp_path / "triplets_llm.csv")
    n = int("juiz" in llm)
    assert r["finais"]["triplas"] == n == len(finais) == len(rede)
    assert {*pb.C, "origem", "juiz_aprova"} <= set(finais.columns) and {"sujeito_no", "governador"} <= set(rede.columns)
    assert r["juiz_na_recaptura"] is ligado and {"juiz_na_segunda_recaptura", "conferir_corrigidas"} <= set(r)


def test_com_tudo_ligado_o_juiz_le_a_corrigida_e_as_duas_recapturas(monkeypatch, tmp_path, nlp):
    svo = [("p1", "festa", "visitar", "obra", "Visitamos a obra e entregamos a escola.")]
    texto = svo[0][-1]

    def etapas(v):
        llm = _LLM(recaptura="(nós; entregar; escola)", juiz="FAIL: sujeito trocado", corretor="(nós; visitar; obra)")
        _rodar(monkeypatch, tmp_path, nlp, llm, texto, svo, juiz_na_recaptura=v, juiz_na_segunda_recaptura=v,
               conferir_corrigidas=v)
        return llm.etapas
    # desligado: so a do SVO passa pelo juiz, e o corretor tem uma rodada
    assert etapas(False) == ["recaptura", "juiz", "corretor"]
    # ligado: SVO e recapturada no juiz; duas corretoras, uma corrigida no juiz; 2a rodada; 2a recaptura
    assert etapas(True) == ["recaptura", "juiz", "juiz", "corretor", "corretor", "juiz", "corretor", "recaptura"]


# ---------------------------------------------------------------- modelo local na 1a recaptura

LOCAL = "ollama:svo-recaptura-qwen2b:v1"
TEXTO = "Entregamos a escola."
MENSAGEM_DO_TREINO = (
    "Liste as relações novas dos verbos indicados na frase, uma por linha, no formato (sujeito; verbo; objeto). "
    "Escreva o verbo no infinitivo e só o núcleo do sujeito e do objeto, em minúscula e no singular. "
    "Use [agente implícito] na passiva sem agente. Não repita as relações já extraídas. "
    "A frase anterior só ajuda a identificar o sujeito. Se nenhum verbo indicado tiver relação nova, "
    "responda NENHUMA.\n\n"
    "Frase anterior:\n(início do post)\nFrase:\nEntregamos a escola.\nVerbos indicados:\nentregamos\n"
    "Relações já extraídas desta frase:\nNENHUMA")


class _Rede:
    """No lugar do ``urlopen``: responde pelo modelo pedido e guarda (url, corpo). ``modelos=None`` = Ollama desligado."""

    def __init__(self, modelos=("svo-recaptura-qwen2b:v1",), **respostas):
        self.modelos, self.respostas, self.pedidos = modelos, respostas, []

    def __call__(self, req, timeout=None):
        url = req if isinstance(req, str) else req.full_url
        if url.startswith("http://127.0.0.1") and self.modelos is None:
            raise pb.lc.urllib.error.URLError("recusada")
        if url.endswith("/api/tags"):
            dados = {"models": [{"name": m} for m in self.modelos]}
        else:
            corpo = pb.json.loads(req.data)
            self.pedidos.append((url, corpo))
            texto = self.respostas["local" if url.startswith("http://127.0.0.1") else "nuvem"]
            dados = {"message": {"content": texto(corpo) if callable(texto) else texto}, "prompt_eval_count": 7,
                     "eval_count": 2}
        import io
        return io.BytesIO(pb.json.dumps(dados).encode("utf-8"))


def _rodar_com_rede(monkeypatch, tmp_path, nlp, rede, local=LOCAL, **opcoes):
    monkeypatch.setattr(pb.lc.urllib.request, "urlopen", rede)
    monkeypatch.setattr(pb.lc.time, "sleep", lambda s: None)
    monkeypatch.setenv("OLLAMA_API_KEY", "falsa")
    monkeypatch.setenv("OLLAMA_CACHE", str(tmp_path / "cache.jsonl"))
    a, CFG = pb.ler_argumentos(["--saida", str(tmp_path), "--recaptura-local", local or ""])
    CFG.update(opcoes)
    params = pb.yaml.safe_load((pb.RAIZ / "configs" / "params.yaml").read_text(encoding="utf-8"))
    posts = pd.DataFrame([{"post_id": "p1", "message": TEXTO}])
    return pb.rodar(a, CFG, params, rc.carregar_prompts(a.prompts), nlp, pd.DataFrame(columns=[*pb.C, "sentenca"]),
                    posts, None)


def test_recaptura_local_so_na_primeira_etapa(monkeypatch, tmp_path, nlp):
    rede = _Rede(local="(nós; entregar; obra)", nuvem="FAIL: objeto errado")
    r = _rodar_com_rede(monkeypatch, tmp_path, nlp, rede, juiz_na_recaptura=True)
    (url, corpo), *outros = rede.pedidos
    assert url == "http://127.0.0.1:11434/api/chat" and corpo["model"] == "svo-recaptura-qwen2b:v1"
    assert corpo["messages"] == [{"role": "user", "content": MENSAGEM_DO_TREINO}]
    assert corpo["think"] is False and corpo["options"] == {"temperature": 0, "num_predict": 200}
    # juiz, corretor e 2a recaptura: Gemma, com os prompts de sempre
    assert len(outros) == 3 and all(u.startswith("https://") and c["model"] == "gemma4:31b" for u, c in outros)
    instrucao = rc.carregar_prompts(pb.RAIZ / "configs" / "prompts")["recaptura"]["instrucao"].strip()
    assert outros[-1][1]["messages"][0]["content"].startswith(instrucao)
    assert r["recaptura_local"] == LOCAL and r["respostas_vazias_local"] == 0
    assert r["consultas"]["recaptura"] == {"api": 0, "local": 1, "cache": 0, "tokens_entrada": 7, "tokens_saida": 2}
    assert {k: v["api"] for k, v in r["consultas"].items()} == {"recaptura": 0, "juiz": 1, "corretor": 1,
                                                               "segunda_recaptura": 1}


def test_sem_modelo_local_nada_muda(monkeypatch, tmp_path, nlp):
    rede = _Rede(modelos=None, nuvem="NENHUMA")
    r = _rodar_com_rede(monkeypatch, tmp_path, nlp, rede, local=None)
    prompts = rc.carregar_prompts(pb.RAIZ / "configs" / "prompts")
    assert set(prompts) == {"recaptura", "juiz", "corretor"} and r["prompts_versao"] == rc.versao_dos_prompts(prompts)
    assert r["recaptura_local"] is None and all(c["model"] == "gemma4:31b" for _, c in rede.pedidos)


@pytest.mark.parametrize("modelos,aviso", [(None, "não respondeu"), (("outro:v1",), "ollama pull hf.co/")])
def test_sem_ollama_ou_sem_o_modelo_para_antes_do_gemma(monkeypatch, tmp_path, nlp, modelos, aviso):
    rede = _Rede(modelos=modelos, local="NENHUMA", nuvem="NENHUMA")
    with pytest.raises(RuntimeError, match=aviso) as erro:
        _rodar_com_rede(monkeypatch, tmp_path, nlp, rede)
    assert not rede.pedidos and "recaptura_local: null" in str(erro.value)


def test_com_tudo_no_cache_roda_com_o_ollama_desligado(monkeypatch, tmp_path, nlp):
    # a resposta vazia do modelo local vale NENHUMA e e contada, tambem quando vem do cache
    ligada = _rodar_com_rede(monkeypatch, tmp_path, nlp, _Rede(local="", nuvem="NENHUMA"))
    desligada = _Rede(modelos=None)
    r = _rodar_com_rede(monkeypatch, tmp_path, nlp, desligada)
    assert not desligada.pedidos and r["consultas"]["recaptura"]["cache"] == 1
    assert ligada["respostas_vazias_local"] == r["respostas_vazias_local"] == 1


def test_tripla_que_o_juiz_nao_respondeu_fica_fora_e_e_contada(monkeypatch, tmp_path, nlp):
    # a rodada segue; a tripla nao vai ao corretor, nem volta pela 2a recaptura, que nao passa pelo juiz
    def nuvem(corpo):
        return "" if "PASS" in corpo["messages"][0]["content"] else "(nós; entregar; escola)"
    rede = _Rede(local="(nós; entregar; escola)", nuvem=nuvem)
    r = _rodar_com_rede(monkeypatch, tmp_path, nlp, rede, juiz_na_recaptura=True, juiz_na_segunda_recaptura=False)
    assert r["finais"]["triplas"] == 0 and r["sem_resposta"] == 1
    assert "corretor" not in r["consultas"] or r["consultas"]["corretor"]["api"] == 0
    segunda = rede.pedidos[-1][1]["messages"][-1]["content"]
    assert "SEM RESPOSTA" not in segunda and "sem resposta" not in segunda


def test_recaptura_local_so_aceita_o_ollama_local():
    with pytest.raises(ValueError, match="recaptura_local"):
        pb.ler_argumentos(["--saida", "x", "--recaptura-local", "nuvem:gemma4:31b"])
