"""Clientes de LLM (Ollama local/nuvem, OpenAI), cache em disco e montagem das mensagens, sem rede."""
import io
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
    assert lc.chat_da_especificacao("nuvem:gemma4:31b").think is None


def test_cache_vazio_no_ambiente_conta_como_nao_definido(tmp_path, monkeypatch):
    monkeypatch.setenv("OLLAMA_CACHE", "")
    lc.ligar_cache(tmp_path)
    assert lc.os.environ["OLLAMA_CACHE"] == str(tmp_path / "cache_ollama.jsonl")


def test_ollama_local_e_nuvem_pela_especificacao(monkeypatch):
    monkeypatch.setenv("OLLAMA_API_KEY", "teste")
    local = lc.chat_da_especificacao("ollama:gemma4")
    nuvem = lc.chat_da_especificacao("nuvem:gemma4:31b@think")
    assert local.url == "http://localhost:11434" and "Authorization" not in local.cabecalhos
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
