"""Clientes de LLM (Ollama local/nuvem, OpenAI), cache em disco e montagem das mensagens, sem rede."""
import io
import pytest
import json

import llm_cliente as lc


def test_cache_em_disco_reaproveita_resposta(tmp_path, monkeypatch):
    chamadas = []

    def falso_urlopen(req, timeout=None):
        chamadas.append(req)
        return io.BytesIO(json.dumps({"message": {"content": " PASS "}}).encode("utf-8"))

    monkeypatch.setattr(lc.urllib.request, "urlopen", falso_urlopen)
    monkeypatch.setenv("OLLAMA_CACHE", str(tmp_path / "cache.jsonl"))
    msgs = [{"role": "user", "content": "julgue"}]

    chat = lc.ChatOllama("gemma", paralelo=1)
    assert chat.chat(msgs) == "PASS"
    assert chat.chat(msgs) == "PASS"
    assert len(chamadas) == 1                      # a segunda veio do cache

    novo = lc.ChatOllama("gemma", paralelo=1)      # nova execucao le o arquivo
    assert novo.chat(msgs) == "PASS"
    assert novo.chat(msgs, max_novos=50) == "PASS"  # corpo diferente -> nova chamada
    assert len(chamadas) == 2


def test_ligar_cache_padrao_na_saida_e_sem_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("OLLAMA_CACHE", "")          # registra o estado original para restaurar
    monkeypatch.delenv("OLLAMA_CACHE")
    lc.ligar_cache(tmp_path)
    assert lc.os.environ["OLLAMA_CACHE"] == str(tmp_path / "cache_ollama.jsonl")
    lc.ligar_cache(tmp_path, ligado=False)
    assert "OLLAMA_CACHE" not in lc.os.environ


def test_rodada_interrompida_pela_cota_retoma_sem_repagar(tmp_path, monkeypatch):
    chamadas = []

    def cota_acaba_na_segunda(req, timeout=None):
        chamadas.append(req)
        if len(chamadas) == 2:
            raise lc.urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO(b"usage limit reached"))
        return io.BytesIO(json.dumps({"message": {"content": "R"}}).encode("utf-8"))

    monkeypatch.setattr(lc.urllib.request, "urlopen", cota_acaba_na_segunda)
    monkeypatch.setenv("OLLAMA_CACHE", "")          # registra o estado original para restaurar
    monkeypatch.delenv("OLLAMA_CACHE")
    lc.ligar_cache(tmp_path)
    frases = [[{"role": "user", "content": f"frase {i}"}] for i in range(3)]

    chat = lc.ChatOllama("gemma", paralelo=1)
    assert chat.chat(frases[0]) == "R"
    try:
        chat.chat(frases[1])
        assert False, "devia parar pela cota"
    except RuntimeError:
        pass

    chamadas.clear()
    monkeypatch.setattr(lc.urllib.request, "urlopen",
                        lambda req, timeout=None: chamadas.append(req) or io.BytesIO(
                            json.dumps({"message": {"content": "R"}}).encode("utf-8")))
    retomada = lc.ChatOllama("gemma", paralelo=1)       # chave nova, mesmo comando
    assert [retomada.chat(f) for f in frases] == ["R", "R", "R"]
    assert len(chamadas) == 2                           # so as frases 1 e 2; a 0 veio do disco


def test_openai_tira_temperatura_recusada_e_usa_cache(tmp_path, monkeypatch):
    corpos = []

    def falso_urlopen(req, timeout=None):
        corpo = json.loads(req.data)
        corpos.append(corpo)
        if "temperature" in corpo:
            raise lc.urllib.error.HTTPError("u", 400, "x", {}, io.BytesIO(b"Unsupported parameter: 'temperature'"))
        if corpo["reasoning_effort"] == "none" and corpo["model"] == "gpt-5-nano":
            raise lc.urllib.error.HTTPError("u", 400, "x", {}, io.BytesIO(b"Unsupported value: reasoning_effort"))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": " PASS "}}]}).encode("utf-8"))

    monkeypatch.setattr(lc.urllib.request, "urlopen", falso_urlopen)
    monkeypatch.setenv("OPENAI_API_KEY", "teste")
    monkeypatch.setenv("OLLAMA_CACHE", str(tmp_path / "cache.jsonl"))
    msgs = [{"role": "system", "content": "julgue"}, {"role": "user", "content": "x"}]

    chat = lc.chat_da_especificacao("openai:gpt-6-luna")
    assert chat.chat(msgs) == "PASS"
    assert [("temperature" in c) for c in corpos] == [True, False]   # recusou e seguiu sem
    assert corpos[-1]["reasoning_effort"] == "none" and corpos[-1]["messages"][0]["role"] == "system"
    assert lc.chat_da_especificacao("openai:gpt-6-luna").chat(msgs) == "PASS"
    assert len(corpos) == 2                                          # a nova instancia leu do cache

    assert lc.chat_da_especificacao("openai:gpt-5-nano").chat(msgs) == "PASS"
    assert corpos[-1]["reasoning_effort"] == "minimal"               # GPT-5 original nao aceita none


def test_sufixo_liga_raciocinio_por_modelo(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "teste")
    monkeypatch.setenv("OLLAMA_API_KEY", "teste")
    assert lc.chat_da_especificacao("openai:gpt-6-luna@medium").esforco == "medium"
    assert lc.chat_da_especificacao("openai:gpt-6-luna").esforco == "none"
    g = lc.chat_da_especificacao("nuvem:gemma4:31b@think")
    assert g.think is True and g.modelo == "gemma4:31b"
    assert lc.chat_da_especificacao("nuvem:gemma4:31b").think is False


def test_cache_vazio_no_ambiente_conta_como_nao_definido(tmp_path, monkeypatch):
    monkeypatch.setenv("OLLAMA_CACHE", "")
    lc.ligar_cache(tmp_path)
    assert lc.os.environ["OLLAMA_CACHE"] == str(tmp_path / "cache_ollama.jsonl")


def test_ollama_local_e_nuvem_pela_especificacao(monkeypatch):
    monkeypatch.setenv("OLLAMA_API_KEY", "teste")
    local = lc.chat_da_especificacao("ollama:gemma4")
    nuvem = lc.chat_da_especificacao("nuvem:gemma4:31b@think")
    assert local.url == "http://127.0.0.1:11434" and "Authorization" not in local.cabecalhos
    assert nuvem.url == "https://ollama.com" and nuvem.cabecalhos["Authorization"] == "Bearer teste"


def test_preencher_substitui_campos_em_str_dict_e_lista():
    molde = {"frase": "{sentenca}", "itens": ["{verbo}", 3]}
    assert lc.preencher(molde, {"sentenca": "S", "verbo": "v"}) == {"frase": "S", "itens": ["v", 3]}


def test_mensagens_do_bloco_poe_instrucao_exemplos_e_entrada():
    bloco = {"instrucao": "Escolha.", "entrada": "Texto: {sentenca}",
             "exemplos": [{"sentenca": "X", "resposta": "1"}]}
    m = lc.mensagens_do_bloco(bloco, "Texto: Y")
    assert [x["role"] for x in m] == ["system", "user", "assistant", "user"]
    assert m[1]["content"] == "Texto: X" and m[2]["content"] == "1" and m[3]["content"] == "Texto: Y"
    assert lc.texto_triplas([]) == "NENHUMA" and lc.texto_triplas([("a", "b", "c")]) == "(a; b; c)"


def _urlopen_que_responde(corpos, resposta):
    def falso_urlopen(req, timeout=None):
        corpos.append(json.loads(req.data.decode("utf-8")))
        return io.BytesIO(json.dumps(resposta).encode("utf-8"))
    return falso_urlopen


def test_sem_sufixo_manda_think_false(monkeypatch):
    # modelo que raciocina por padrao (qwen3) gastava o limite de tokens pensando e voltava vazio
    corpos = []
    monkeypatch.delenv("OLLAMA_CACHE", raising=False)
    monkeypatch.setattr(lc.urllib.request, "urlopen", _urlopen_que_responde(corpos, {"message": {"content": "ok"}}))
    lc.chat_da_especificacao("ollama:qwen3:8b").chat([{"role": "user", "content": "x"}], 10)
    lc.chat_da_especificacao("ollama:qwen3:8b@think").chat([{"role": "user", "content": "x"}], 10)
    assert corpos[0]["think"] is False and corpos[0]["options"]["num_predict"] == 10
    assert corpos[1]["think"] is True and corpos[1]["options"]["num_predict"] == 10 + 4096


def test_resposta_vazia_gera_erro_e_nao_grava_cache(tmp_path, monkeypatch):
    corpos = []
    cache = tmp_path / "cache.jsonl"
    monkeypatch.setenv("OLLAMA_CACHE", str(cache))
    monkeypatch.setattr(lc.urllib.request, "urlopen", _urlopen_que_responde(
        corpos, {"message": {"content": "", "thinking": "pensando..."}, "done_reason": "length"}))
    try:
        lc.ChatOllama("qwen3:8b").chat([{"role": "user", "content": "x"}], 10)
        raise AssertionError("deveria falhar")
    except lc.RespostaVazia as erro:
        assert "length" in str(erro)
    assert len(corpos) == 1                                   # nao repete a chamada
    assert not cache.exists() or cache.read_text(encoding="utf-8") == ""


def _chat_com_falhas(monkeypatch, falhas, ok="PASS"):
    """ChatOllama cujo ``urlopen`` levanta ``falhas`` em ordem e depois responde ``ok``; devolve tambem as esperas."""
    esperas, fila, pedidos = [], list(falhas), []

    def falso_urlopen(req, timeout=None):
        pedidos.append(json.loads(req.data))
        if fila:
            raise fila.pop(0)
        return io.BytesIO(json.dumps({"message": {"content": ok}}).encode("utf-8"))

    monkeypatch.delenv("OLLAMA_CACHE", raising=False)
    monkeypatch.setattr(lc.urllib.request, "urlopen", falso_urlopen)
    monkeypatch.setattr(lc.time, "sleep", esperas.append)
    return lc.ChatOllama("gemma4:31b"), esperas, pedidos


def _http(codigo, texto=""):
    return lc.urllib.error.HTTPError("u", codigo, "erro", {}, io.BytesIO(texto.encode("utf-8")))


MSG = [{"role": "user", "content": "x"}]


def test_queda_de_ate_60_segundos_nao_para_a_rodada(monkeypatch):
    falhas = [lc.urllib.error.URLError("sem rede"), _http(429, "too many requests"), _http(503),
              TimeoutError(), _http(500)]
    chat, esperas, pedidos = _chat_com_falhas(monkeypatch, falhas)
    assert chat.chat(MSG, 10) == "PASS"
    assert esperas == [2, 4, 8, 16, 30] and sum(esperas) == 60 and len(pedidos) == 6


def test_depois_de_60_segundos_devolve_o_erro(monkeypatch):
    chat, esperas, _ = _chat_com_falhas(monkeypatch, [lc.urllib.error.URLError("sem rede")] * 6)
    with pytest.raises(lc.urllib.error.URLError):
        chat.chat(MSG, 10)
    assert sum(esperas) == 60


@pytest.mark.parametrize("erro,aviso", [(_http(401), "401"), (_http(404, "model not found"), "404"),
                                        (_http(429, "you reached your usage limit"), "cota")])
def test_erro_que_nao_passa_sozinho_para_na_hora(monkeypatch, erro, aviso):
    chat, esperas, pedidos = _chat_com_falhas(monkeypatch, [erro])
    with pytest.raises(RuntimeError, match=aviso):
        chat.chat(MSG, 10)
    assert not esperas and len(pedidos) == 1


def test_vazia_duas_vezes_vira_sem_resposta_e_fica_fora_do_cache(tmp_path, monkeypatch):
    corpos, cache = [], tmp_path / "cache.jsonl"
    monkeypatch.setenv("OLLAMA_CACHE", str(cache))
    monkeypatch.setattr(lc.urllib.request, "urlopen", _urlopen_que_responde(
        corpos, {"message": {"content": ""}, "done_reason": "length"}))
    lc.zerar_uso()
    chat = lc.ChatOllama("gemma4:31b", think=True)
    chat.sem_resposta = "SEM RESPOSTA"
    assert chat.chat(MSG, 10) == "SEM RESPOSTA" and lc.sem_resposta() == 1
    assert [c["options"]["num_predict"] for c in corpos] == [10 + 4096, 10 + 16384, 10 + 16384]
    assert not cache.exists()                                 # a proxima rodada tenta de novo


def test_erro_cancela_o_resto_da_fila(monkeypatch):
    chat, _, pedidos = _chat_com_falhas(monkeypatch, [_http(401) for _ in range(500)])
    chat.paralelo = 3
    with pytest.raises(RuntimeError, match="401"):
        chat.mapear(lambda i: chat.chat(MSG, 10), list(range(500)))
    assert len(pedidos) < 500


def test_dez_vazias_seguidas_param_a_rodada(monkeypatch):
    monkeypatch.delenv("OLLAMA_CACHE", raising=False)
    monkeypatch.setattr(lc.urllib.request, "urlopen", _urlopen_que_responde([], {"message": {"content": ""}}))
    chat = lc.ChatOllama("gemma4:31b")
    chat.sem_resposta = "SEM RESPOSTA"
    assert [chat.chat(MSG, 10) for _ in range(9)] == ["SEM RESPOSTA"] * 9
    with pytest.raises(lc.RespostaVazia, match="10 respostas vazias seguidas"):
        chat.chat(MSG, 10)


def test_uso_soma_tokens_das_chamadas_reais(tmp_path, monkeypatch):
    monkeypatch.setenv("OLLAMA_CACHE", str(tmp_path / "cache.jsonl"))
    monkeypatch.setattr(lc.urllib.request, "urlopen", _urlopen_que_responde(
        [], {"message": {"content": "PASS"}, "prompt_eval_count": 100, "eval_count": 7}))
    lc.zerar_uso()
    chat = lc.ChatOllama("gemma")
    chat.chat([{"role": "user", "content": "a"}])
    chat.chat([{"role": "user", "content": "a"}])               # cache: nao conta
    chat.chat([{"role": "user", "content": "b"}])
    assert lc.uso() == {"chamadas": 2, "tokens_entrada": 200, "tokens_saida": 14}


def test_testar_modelo_devolve_resposta_e_tempo(monkeypatch):
    corpos = []
    monkeypatch.setattr(lc.urllib.request, "urlopen", _urlopen_que_responde(corpos, {"message": {"content": "ok"}}))
    r = lc.testar_modelo("ollama:qwen3:8b")
    assert r["spec"] == "ollama:qwen3:8b" and r["resposta"] == "ok" and r["segundos"] >= 0


def test_raciocinio_sem_espaco_repete_uma_vez_com_limite_maior(tmp_path, monkeypatch):
    # done_reason=length com @think: repete com orcamento maior e grava no cache sob a chave original
    cache = tmp_path / "cache.jsonl"
    monkeypatch.setenv("OLLAMA_CACHE", str(cache))
    corpos, respostas = [], iter([
        {"message": {"content": "", "thinking": "..."}, "done_reason": "length"},
        {"message": {"content": "PASS"}, "done_reason": "stop"}])

    class R:
        def __init__(self, d): self.d = d
        def read(self): return json.dumps(self.d).encode()
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def falso_urlopen(req, timeout=None):
        corpos.append(json.loads(req.data))
        return R(next(respostas))

    monkeypatch.setattr(lc.urllib.request, "urlopen", falso_urlopen)
    chat = lc.ChatOllama("gemma4:31b", think=True)
    assert chat.chat([{"role": "user", "content": "x"}], 10) == "PASS"
    assert [c["options"]["num_predict"] for c in corpos] == [10 + 4096, 10 + 16384]
    assert lc.ChatOllama("gemma4:31b", think=True).chat([{"role": "user", "content": "x"}], 10) == "PASS"
    assert len(corpos) == 2                                         # a segunda vez vem do cache
