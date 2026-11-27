"""Clientes de LLM da extracao: Ollama (local ou nuvem) e OpenAI, com cache em disco e montagem das mensagens.

Especificacao do modelo (``chat_da_especificacao``): ``nuvem:<m>`` (API https://ollama.com, chave em
``OLLAMA_API_KEY``), ``ollama:<m>`` (daemon local) ou ``openai:<m>`` (chave em ``OPENAI_API_KEY``). O sufixo
``@<raciocinio>`` liga o raciocinio so daquele modelo: ``nuvem:gemma4:31b@think`` (padrao do projeto) ou
``openai:gpt-6-luna@medium``. Chaves so em variavel de ambiente (ou no registro do usuario no Windows),
nunca em arquivo.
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


class ChatOllama:
    """Modelo do Ollama (local ou nuvem) com ``chat(mensagens) -> texto``, em paralelo.

    O papel ``system`` abre o primeiro turno do usuario (o Gemma nao tem ``system``). ``think`` liga o
    raciocinio (``True`` no Gemma 4; ``low``/``medium`` no gpt-oss); o pensamento vem a parte e e descartado.
    Temperatura 0; ate 4 tentativas por chamada (rede e limite da nuvem); cota mensal esgotada para na hora.
    """

    URL_NUVEM = "https://ollama.com"

    def __init__(self, modelo: str, url: str = "http://localhost:11434", paralelo: int = 4, think=None):
        self.modelo, self.url, self.paralelo, self.think = modelo, url.rstrip("/"), paralelo, think
        self.cabecalhos = {"Content-Type": "application/json"}
        if self.url.startswith("https://"):
            self.cabecalhos["Authorization"] = f"Bearer {_chave_de_ambiente('OLLAMA_API_KEY')}"
            _usar_certificados_do_sistema()
        self.cache = CacheRespostas()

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

    def chat(self, mensagens: list, max_novos: int = 300) -> str:
        """Uma chamada a `/api/chat` (ou a resposta do cache). `max_novos` limita os tokens da resposta; com
        raciocínio ligado, somam-se 4.096 para o pensamento, que é descartado."""
        msgs = [dict(m) for m in mensagens]
        if msgs and msgs[0]["role"] == "system":
            sistema = msgs.pop(0)["content"]
            msgs[0] = {"role": "user", "content": f"{sistema}\n\n{msgs[0]['content']}"}
        orcamento = max_novos if self.think is None else max_novos + 4096
        corpo = {"model": self.modelo, "messages": msgs, "stream": False,
                 "options": {"temperature": 0, "num_predict": orcamento}}
        if self.think is not None:
            corpo["think"] = self.think
        chave = self.cache.chave(corpo)
        if chave in self.cache.respostas:
            return self.cache.respostas[chave]
        req = urllib.request.Request(f"{self.url}/api/chat", data=json.dumps(corpo).encode("utf-8"),
                                     headers=self.cabecalhos)
        for tentativa in range(4):
            try:
                with urllib.request.urlopen(req, timeout=900) as r:
                    resposta = json.loads(r.read().decode("utf-8"))["message"]["content"].strip()
                self.cache.gravar(chave, resposta)
                return resposta
            except urllib.error.HTTPError as erro:
                if erro.code == 429 and "usage limit" in erro.read().decode("utf-8", "ignore").lower():
                    raise RuntimeError("cota da nuvem do Ollama esgotada (HTTP 429)") from erro
                if tentativa == 3:
                    raise
            except Exception:  # noqa: BLE001 - rede: tenta de novo
                if tentativa == 3:
                    raise
            time.sleep(2 ** tentativa)
        return ""

    def mapear(self, funcao, itens: list) -> list:
        """Aplica `funcao` a cada item com até `paralelo` chamadas simultâneas, mantendo a ordem."""
        with ThreadPoolExecutor(max_workers=self.paralelo) as ex:
            return list(ex.map(funcao, itens))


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
            return self.cache.respostas[chave]
        for tentativa in range(5):
            corpo = {**base, "temperature": 0} if self.com_temperatura else base
            req = urllib.request.Request(f"{self.URL}/chat/completions", data=json.dumps(corpo).encode("utf-8"),
                                         headers=self.cabecalhos)
            try:
                with urllib.request.urlopen(req, timeout=900) as r:
                    msg = json.loads(r.read().decode("utf-8"))["choices"][0]["message"]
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
        with ThreadPoolExecutor(max_workers=self.paralelo) as ex:
            return list(ex.map(funcao, itens))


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
