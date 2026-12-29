"""Clientes de LLM da extracao: Ollama (local ou nuvem) e OpenAI, com cache em disco e montagem das mensagens.

Especificacao do modelo (``chat_da_especificacao``): ``nuvem:<m>`` (API https://ollama.com, chave em
``OLLAMA_API_KEY``), ``ollama:<m>`` (daemon local) ou ``openai:<m>`` (chave em ``OPENAI_API_KEY``). O sufixo
``@<raciocinio>`` liga o raciocinio so daquele modelo: ``nuvem:gemma4:31b@think`` (padrao do projeto) ou
``openai:gpt-6-luna@medium``; sem sufixo, o raciocinio vai desligado. Chaves so em variavel de ambiente (ou no
registro do usuario no Windows), nunca em arquivo.

``testar_modelo(spec)`` faz uma chamada curta, sem cache, para conferir se o modelo responde. ``uso()`` soma
chamadas e tokens das chamadas reais (as respostas do cache nao contam); ``zerar_uso()`` recomeca a conta.
``consultas()`` separa por etapa (``marcar_etapa``) o que foi a API, ao modelo local e ao cache.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

# 127.0.0.1 e nao localhost: no Windows, localhost tenta antes o IPv6 e perde 2 s por chamada
URL_LOCAL = "http://127.0.0.1:11434"

_USO = {"chamadas": 0, "tokens_entrada": 0, "tokens_saida": 0}
_CONSULTAS = {}          # etapa -> contadores de ``consultas()``
_ETAPA = {"atual": None}
_TRAVA_USO = threading.Lock()
_SEM_RESPOSTA = {"total": 0}

ESPERAS = (2, 4, 8, 16, 30)   # segundos entre as tentativas de uma chamada ao Ollama: 60 no total
MAX_VAZIAS_SEGUIDAS = 10      # com ``sem_resposta``: a partir daqui o defeito e do modelo, e a rodada para


def zerar_uso() -> None:
    """Recomeça a conta de chamadas e tokens."""
    with _TRAVA_USO:
        _USO.update(chamadas=0, tokens_entrada=0, tokens_saida=0)
        _CONSULTAS.clear()
        _SEM_RESPOSTA["total"] = 0
        _ETAPA["atual"] = None


def sem_resposta() -> int:
    """Consultas que terminaram sem texto desde o último ``zerar_uso`` (ver ``ChatOllama.sem_resposta``)."""
    with _TRAVA_USO:
        return _SEM_RESPOSTA["total"]


def marcar_etapa(nome: str) -> None:
    """As consultas seguintes contam para a etapa ``nome``."""
    with _TRAVA_USO:
        _ETAPA["atual"] = nome
        _CONSULTAS.setdefault(nome, {"api": 0, "local": 0, "cache": 0, "tokens_entrada": 0, "tokens_saida": 0})


def consultas() -> dict:
    """Por etapa: consultas à API, ao modelo local e respondidas pelo cache, e os tokens das que foram feitas."""
    with _TRAVA_USO:
        return {etapa: dict(c) for etapa, c in _CONSULTAS.items()}


def _contar(destino: str, entrada=0, saida=0) -> None:
    with _TRAVA_USO:
        c = _CONSULTAS.get(_ETAPA["atual"])
        if c is not None:
            c[destino] += 1
            c["tokens_entrada"] += int(entrada or 0)
            c["tokens_saida"] += int(saida or 0)


def uso() -> dict:
    """Chamadas reais e tokens (entrada; saída com o raciocínio) desde o último ``zerar_uso``."""
    with _TRAVA_USO:
        return dict(_USO)


def _somar_uso(entrada, saida) -> None:
    with _TRAVA_USO:
        _USO["chamadas"] += 1
        _USO["tokens_entrada"] += int(entrada or 0)
        _USO["tokens_saida"] += int(saida or 0)


class RespostaVazia(RuntimeError):
    """O modelo devolveu texto vazio (ex.: o limite de tokens acabou no raciocínio)."""


class CacheRespostas:
    """Cache opcional em disco (JSONL, caminho em ``OLLAMA_CACHE``; vale para o Ollama e a OpenAI): cada
    resposta e gravada ao chegar e reaproveitada numa nova execucao, para nao perder chamadas pagas se a cota
    acabar no meio de uma rodada. Chave = SHA-256 do corpo da requisicao (modelo, mensagens, opcoes); a chave
    da API nao entra, entao trocar de conta continua de onde parou."""

    _trava = threading.Lock()   # chamadas em paralelo gravam no mesmo arquivo

    def __init__(self):
        self.arquivo = os.environ.get("OLLAMA_CACHE")
        self.respostas = {}
        if self.arquivo and os.path.exists(self.arquivo):
            with open(self.arquivo, encoding="utf-8") as f:
                for linha in f:
                    if linha.strip():
                        r = json.loads(linha)
                        self.respostas[r["chave"]] = r["resposta"]

    def chave(self, corpo: dict):
        """SHA-256 do corpo da requisição; `None` com o cache desligado."""
        if not self.arquivo:
            return None
        return hashlib.sha256(json.dumps(corpo, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()

    def gravar(self, chave, resposta: str) -> None:
        """Guarda a resposta na memória e acrescenta uma linha ao JSONL (seguro com chamadas em paralelo)."""
        if chave:
            self.respostas[chave] = resposta
            with self._trava, open(self.arquivo, "a", encoding="utf-8") as f:
                f.write(json.dumps({"chave": chave, "resposta": resposta}, ensure_ascii=False) + "\n")


def ligar_cache(saida, ligado: bool = True) -> None:
    """Liga o cache das respostas em ``<saida>/cache_ollama.jsonl``, salvo se ``OLLAMA_CACHE`` ja aponta para
    outro arquivo. Rodar de novo o mesmo comando retoma de onde parou sem repagar chamadas; ``ligado=False``
    (``--sem-cache``) desliga."""
    if not ligado:
        os.environ.pop("OLLAMA_CACHE", None)
        return
    if not os.environ.get("OLLAMA_CACHE"):          # vazia conta como nao definida
        os.environ["OLLAMA_CACHE"] = os.path.join(str(saida), "cache_ollama.jsonl")


def _chave_de_ambiente(nome: str) -> str:
    """Valor da variavel de ambiente; no Windows, cai para o registro do usuario (HKCU\\Environment)
    quando a variavel foi definida depois de o processo abrir. Nunca grava a chave em arquivo."""
    valor = os.environ.get(nome)
    if not valor and os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                valor = winreg.QueryValueEx(k, nome)[0]
        except OSError:
            valor = None
    if not valor:
        raise RuntimeError(f"defina a variavel de ambiente {nome}")
    return valor


def _usar_certificados_do_sistema() -> None:
    """truststore usa os certificados do Windows (proxy/antivirus que inspeciona HTTPS)."""
    try:
        import truststore

        truststore.inject_into_ssl()
    except ImportError:
        pass


def _mapear(funcao, itens: list, paralelo: int) -> list:
    """``funcao`` em cada item, com ate ``paralelo`` de uma vez e na mesma ordem. No primeiro erro, cancela o que
    ainda nao comecou: a fila nao segue consumindo a API."""
    with ThreadPoolExecutor(max_workers=paralelo) as ex:
        futuros = [ex.submit(funcao, i) for i in itens]
        try:
            return [f.result() for f in futuros]
        except BaseException:
            ex.shutdown(wait=False, cancel_futures=True)
            raise


class ChatOllama:
    """Modelo do Ollama (local ou nuvem) com ``chat(mensagens) -> texto``, em paralelo.

    O papel ``system`` abre o primeiro turno do usuario (o Gemma nao tem ``system``). ``think`` liga o
    raciocinio (``True`` no Gemma 4; ``low``/``medium`` no gpt-oss); o pensamento vem a parte e e descartado.
    Sem ``think`` o raciocinio vai desligado (``False``): modelo que raciocina por padrao (qwen3) gastaria o
    limite de tokens pensando. Resposta vazia levanta ``RespostaVazia`` e nao entra no cache.
    Com ``se_vazia``, a resposta vazia vale esse texto, entra no cache e soma em ``vazias``.
    Com ``sem_resposta``, a vazia e tentada mais uma vez e entao vale esse texto, fora do cache, e soma em
    ``lc.sem_resposta()``; ``MAX_VAZIAS_SEGUIDAS`` param a rodada.
    Temperatura 0. Queda da rede, excesso de consultas e erro do servidor: novas tentativas, com as esperas de
    ``ESPERAS``. Cota esgotada, chave recusada e pedido invalido param na hora.
    """

    URL_NUVEM = "https://ollama.com"

    def __init__(self, modelo: str, url: str = URL_LOCAL, paralelo: int = 4, think=None):
        self.modelo, self.url, self.paralelo = modelo, url.rstrip("/"), paralelo
        self.think = False if think is None else think
        self.cabecalhos = {"Content-Type": "application/json"}
        if self.url.startswith("https://"):
            self.cabecalhos["Authorization"] = f"Bearer {_chave_de_ambiente('OLLAMA_API_KEY')}"
            _usar_certificados_do_sistema()
        self.cache = CacheRespostas()
        self.se_vazia, self.vazias = None, 0
        self.sem_resposta, self._vazias_seguidas = None, 0

    @classmethod
    def da_especificacao(cls, spec: str, paralelo: int = 1, think=None) -> "ChatOllama":
        """``ollama:<modelo>`` = daemon local (inclusive tags -cloud da conta logada);
        ``nuvem:<modelo>`` = API direta ``https://ollama.com`` com ``OLLAMA_API_KEY``."""
        tipo, modelo = spec.split(":", 1)
        if tipo == "nuvem":
            return cls(modelo, url=cls.URL_NUVEM, paralelo=paralelo, think=think)
        if tipo == "ollama":
            return cls(modelo, paralelo=paralelo, think=think)
        raise ValueError(f"especificacao de modelo desconhecida: {spec}")

    def _corpo(self, mensagens: list, max_novos: int) -> dict:
        msgs = [dict(m) for m in mensagens]
        if msgs and msgs[0]["role"] == "system":
            sistema = msgs.pop(0)["content"]
            msgs[0] = {"role": "user", "content": f"{sistema}\n\n{msgs[0]['content']}"}
        orcamento = max_novos + 4096 if self.think else max_novos
        return {"model": self.modelo, "messages": msgs, "stream": False, "think": self.think,
                "options": {"temperature": 0, "num_predict": orcamento}}

    def no_cache(self, mensagens: list, max_novos: int = 300) -> bool:
        """True se a resposta desta chamada ja esta no cache."""
        return self.cache.chave(self._corpo(mensagens, max_novos)) in self.cache.respostas

    def _entregar(self, resposta: str) -> str:
        if resposta or self.se_vazia is None:
            return resposta
        with _TRAVA_USO:
            self.vazias += 1
        return self.se_vazia

    def _sem_texto(self, motivo: str) -> str:
        with _TRAVA_USO:
            _SEM_RESPOSTA["total"] += 1
            self._vazias_seguidas += 1
            seguidas = self._vazias_seguidas
        if seguidas >= MAX_VAZIAS_SEGUIDAS:
            raise RespostaVazia(f"{seguidas} respostas vazias seguidas: {motivo}")
        return self.sem_resposta

    def chat(self, mensagens: list, max_novos: int = 300) -> str:
        """Uma chamada a `/api/chat` (ou a resposta do cache). `max_novos` limita os tokens da resposta; com
        raciocínio ligado, somam-se 4.096 para o pensamento, que é descartado. Se o pensamento esgota o limite
        (resposta vazia, ``done_reason=length``), repete uma vez com 16.384 e grava sob a chave original."""
        corpo = self._corpo(mensagens, max_novos)
        chave = self.cache.chave(corpo)
        if chave in self.cache.respostas:
            _contar("cache")
            return self._entregar(self.cache.respostas[chave])
        req = urllib.request.Request(f"{self.url}/api/chat", data=json.dumps(corpo).encode("utf-8"),
                                     headers=self.cabecalhos)
        ampliado = repetida = False
        tentativa = 0
        while True:
            try:
                with urllib.request.urlopen(req, timeout=900) as r:
                    dados = json.loads(r.read().decode("utf-8"))
                _somar_uso(dados.get("prompt_eval_count"), dados.get("eval_count"))
                _contar("api" if self.url == self.URL_NUVEM else "local",
                        dados.get("prompt_eval_count"), dados.get("eval_count"))
                resposta = dados["message"]["content"].strip()
                if not resposta and self.think and not ampliado and dados.get("done_reason") == "length":
                    ampliado = True
                    maior = {**corpo, "options": {**corpo["options"], "num_predict": max_novos + 16384}}
                    req = urllib.request.Request(f"{self.url}/api/chat", data=json.dumps(maior).encode("utf-8"),
                                                 headers=self.cabecalhos)
                    continue
                if not resposta and self.se_vazia is None:
                    motivo = (f"{self.modelo} devolveu resposta vazia (done_reason={dados.get('done_reason')}); "
                              "com 'length', o limite de tokens acabou no raciocinio: desligue o @think ou "
                              "aumente o limite")
                    if self.sem_resposta is None:
                        raise RespostaVazia(motivo)
                    if not repetida:
                        repetida = True
                        continue
                    return self._sem_texto(motivo)
                self._vazias_seguidas = 0
                self.cache.gravar(chave, resposta)
                return self._entregar(resposta)
            except RespostaVazia:
                raise
            except urllib.error.HTTPError as erro:
                texto = erro.read().decode("utf-8", "ignore")
                if erro.code == 429 and "usage limit" in texto.lower():
                    raise RuntimeError("cota da nuvem do Ollama esgotada (HTTP 429)") from erro
                if 400 <= erro.code < 500 and erro.code not in (408, 429):
                    raise RuntimeError(f"o Ollama recusou o pedido ({erro.code}): {texto[:200]}") from erro
                if tentativa == len(ESPERAS):
                    raise
            except Exception:  # noqa: BLE001 - rede: tenta de novo
                if tentativa == len(ESPERAS):
                    raise
            time.sleep(ESPERAS[tentativa])
            tentativa += 1

    def mapear(self, funcao, itens: list) -> list:
        """Aplica `funcao` a cada item com até `paralelo` chamadas simultâneas, mantendo a ordem."""
        return _mapear(funcao, itens, self.paralelo)


class ChatOpenAI:
    """API da OpenAI (Chat Completions, ``https://api.openai.com/v1``), chave so em ``OPENAI_API_KEY``.

    ``esforco`` = ``reasoning_effort`` dos modelos GPT-5 em diante; o padrao e ``none`` (sem raciocinio).
    Temperatura 0 quando o modelo aceita (se a API recusar o
    parametro, a chamada segue sem ele, com o padrao do modelo). Ate 5 tentativas (rede/limite); mesmo cache.
    """

    URL = "https://api.openai.com/v1"

    def __init__(self, modelo: str, paralelo: int = 1, esforco: str = "none"):
        self.modelo, self.paralelo, self.esforco = modelo, paralelo, esforco
        self.cabecalhos = {"Content-Type": "application/json",
                           "Authorization": f"Bearer {_chave_de_ambiente('OPENAI_API_KEY')}"}
        self.com_temperatura = True
        self.cache = CacheRespostas()
        _usar_certificados_do_sistema()

    def chat(self, mensagens: list, max_novos: int = 300) -> str:
        """Uma chamada a `/chat/completions` (ou a resposta do cache); mesmo orçamento de tokens do Ollama."""
        orcamento = max_novos if self.esforco == "none" else max_novos + 4096
        base = {"model": self.modelo, "messages": mensagens, "reasoning_effort": self.esforco,
                "max_completion_tokens": orcamento}
        chave = self.cache.chave(base)
        if chave in self.cache.respostas:
            _contar("cache")
            return self.cache.respostas[chave]
        for tentativa in range(5):
            corpo = {**base, "temperature": 0} if self.com_temperatura else base
            req = urllib.request.Request(f"{self.URL}/chat/completions", data=json.dumps(corpo).encode("utf-8"),
                                         headers=self.cabecalhos)
            try:
                with urllib.request.urlopen(req, timeout=900) as r:
                    dados = json.loads(r.read().decode("utf-8"))
                msg = dados["choices"][0]["message"]
                u = dados.get("usage") or {}
                _somar_uso(u.get("prompt_tokens"), u.get("completion_tokens"))
                _contar("api", u.get("prompt_tokens"), u.get("completion_tokens"))
                resposta = (msg.get("content") or "").strip()
                self.cache.gravar(chave, resposta)
                return resposta
            except urllib.error.HTTPError as erro:
                texto = erro.read().decode("utf-8", "ignore")
                if erro.code == 400 and "temperature" in texto and self.com_temperatura:
                    self.com_temperatura = False          # o modelo so aceita a temperatura padrao
                    continue
                if erro.code == 400 and "reasoning" in texto and base["reasoning_effort"] == "none":
                    base["reasoning_effort"] = "minimal"  # GPT-5 original (gpt-5-nano/mini): menor esforco e minimal
                    continue
                if erro.code in (401, 403) or (erro.code == 429 and "insufficient_quota" in texto):
                    raise RuntimeError(f"API da OpenAI recusou ({erro.code}): {texto[:200]}") from erro
                if tentativa == 4:
                    raise
            except Exception:  # noqa: BLE001 - rede: tenta de novo
                if tentativa == 4:
                    raise
            time.sleep(2 ** tentativa)
        return ""

    def mapear(self, funcao, itens: list) -> list:
        """Aplica `funcao` a cada item com até `paralelo` chamadas simultâneas, mantendo a ordem."""
        return _mapear(funcao, itens, self.paralelo)


def chat_da_especificacao(spec: str, paralelo: int = 1, think=None):
    """``ollama:<m>`` / ``nuvem:<m>`` (Ollama) ou ``openai:<m>`` (OpenAI; ``think`` = ``reasoning_effort``,
    padrao ``none``). Sufixo ``@<raciocinio>`` liga o raciocinio so daquele modelo:
    ``nuvem:gemma4:31b@think`` (``think: true`` do Ollama) ou ``openai:gpt-6-luna@medium``."""
    if "@" in spec:
        spec, think = spec.rsplit("@", 1)
        if not spec.startswith("openai:"):
            think = True if think in ("think", "true") else think
    if spec.startswith("openai:"):
        return ChatOpenAI(spec.split(":", 1)[1], paralelo=paralelo, esforco=think or "none")
    return ChatOllama.da_especificacao(spec, paralelo=paralelo, think=think)


MODELO_PUBLICADO = "hf.co/douglas0531/qwen-2B-SVO-extractor"


def conferir_modelo_local(spec: str, url: str = URL_LOCAL) -> None:
    """Levanta ``RuntimeError``, com o que fazer, se o Ollama nao responde ou nao tem o modelo ``ollama:<modelo>``."""
    modelo = spec.split(":", 1)[1].split("@")[0]
    saida = "Para fazer a recaptura na nuvem, use recaptura_local: null em configs/params.yaml."
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=10) as r:
            nomes = {m.get("name") for m in json.loads(r.read().decode("utf-8")).get("models", [])}
    except OSError as erro:
        raise RuntimeError(f"O Ollama não respondeu em {url}. Abra o Ollama e rode de novo. {saida}") from erro
    if modelo not in nomes and f"{modelo}:latest" not in nomes:
        raise RuntimeError(f"O Ollama não tem o modelo {modelo}. Baixe com `ollama pull {MODELO_PUBLICADO}` e dê "
                           f"o nome com `ollama cp {MODELO_PUBLICADO} {modelo}`. {saida}")


def testar_modelo(spec: str) -> dict:
    """Uma chamada curta, sem cache, para conferir se o modelo responde. Devolve a resposta, o tempo e,
    no Ollama local, a fracao do modelo carregada na GPU (``na_gpu``; ``None`` na nuvem e na OpenAI)."""
    chat = chat_da_especificacao(spec)
    chat.cache.arquivo, chat.cache.respostas = None, {}
    inicio = time.perf_counter()
    resposta = chat.chat([{"role": "user", "content": "Frase: A prefeitura entregou a escola.\n"
                                                      "Responda so com (sujeito; verbo; objeto)."}], 40)
    segundos = round(time.perf_counter() - inicio, 1)
    na_gpu = None
    if isinstance(chat, ChatOllama) and not chat.url.startswith("https://"):
        try:
            with urllib.request.urlopen(f"{chat.url}/api/ps", timeout=10) as r:
                for m in json.loads(r.read().decode("utf-8")).get("models", []):
                    if chat.modelo in (m.get("name"), m.get("model")) and m.get("size"):
                        na_gpu = round(m.get("size_vram", 0) / m["size"], 2)
        except Exception:  # noqa: BLE001 - so informativo
            pass
    return {"spec": spec, "resposta": resposta, "segundos": segundos, "na_gpu": na_gpu}


# ---------------------------------------------------------------- montagem das mensagens

def preencher(molde, campos: dict):
    """``str.format_map`` recursivo em str/dict/list."""
    if isinstance(molde, str):
        return molde.format_map(campos)
    if isinstance(molde, dict):
        return {k: preencher(v, campos) for k, v in molde.items()}
    if isinstance(molde, list):
        return [preencher(v, campos) for v in molde]
    return molde


def mensagens_do_bloco(bloco: dict, entrada: str) -> list:
    """system = ``instrucao``; exemplos few-shot como turnos anteriores; ultimo turno = ``entrada``."""
    msgs = [{"role": "system", "content": bloco["instrucao"].strip()}]
    for ex in bloco.get("exemplos", []):
        msgs.append({"role": "user", "content": preencher(bloco["entrada"], ex).strip()})
        msgs.append({"role": "assistant", "content": str(ex["resposta"]).strip()})
    msgs.append({"role": "user", "content": entrada.strip()})
    return msgs


def texto_triplas(triplas) -> str:
    """Triplas (sujeito, verbo, objeto) no formato que os prompts usam: `(s; v; o)` por linha, ou `NENHUMA`."""
    linhas = [f"({s}; {v}; {o})" for s, v, o in triplas]
    return "\n".join(linhas) if linhas else "NENHUMA"
