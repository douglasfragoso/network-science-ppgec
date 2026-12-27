"""Extracao LLM de ponta a ponta: spaCy -> recaptura por sentenca -> ajustes e regras da rede -> juiz ->
corretor nas reprovadas -> segunda recaptura dos verbos ainda sem tripla aprovada (com o motivo do juiz).

O juiz sempre le as triplas do extrator. Tres opcoes de ``extracao_llm`` dizem o que mais ele le:
``juiz_na_recaptura`` (as da 1a recaptura), ``juiz_na_segunda_recaptura`` e ``conferir_corrigidas``. A tripla que
entra sem juiz fica com ``juiz_resposta`` igual a ``sem juiz``.

``extracao_llm.recaptura_local`` (``ollama:<modelo>``) faz so a 1a recaptura num modelo do Ollama desta maquina, com
``configs/prompts/recaptura_local.md``; as outras etapas seguem no modelo delas.

Dois usos:
- ``--entrada <pasta do notebook 01>`` (``triplets.csv`` + ``posts.csv`` da amostra): sem gabarito; so gera as
  triplas finais (``triplets_llm.csv``, mesmo formato do ``triplets.csv``) para a rede (notebook 03).
- ``--conjunto amostra_rede``: posts com gabarito; gera as triplas e mede P/R/F1 contra o gold.

uso: python pipeline_llm.py (--entrada <pasta> | --conjunto amostra_rede) --saida <pasta> [--posts <csv>]
       [--prompts configs/prompts] [--extrator nuvem:gemma4:31b@think] [--juiz nuvem:gemma4:31b@think]
       [--paralelo 3] [--reusar-recaptura <csv>]
     python pipeline_llm.py --testar-modelo ollama:qwen3:8b      # uma chamada curta, sem cache

Sem opcoes roda a configuracao de ``params.yaml`` (``extracao_llm``): ``modo`` (``nuvem`` ou ``local``) e
``modelo`` valem para todas as etapas; ``extrator``/``juiz`` (ou as opcoes) trocam o modelo de uma etapa. ``--prompts`` e a pasta com
``recaptura.md``, ``juiz.md`` e ``corretor.md``. ``--reusar-recaptura`` pula a recaptura e julga de
novo uma ja feita (para iterar so no juiz). Respostas do LLM ficam em ``<saida>/cache_ollama.jsonl``:
rodar de novo o mesmo comando retoma de onde parou.
Saidas: triplas_finais.csv (cada tripla com origem, sentenca_id, veredito do juiz, casa com o gold),
nao_encontradas.csv (gold que faltou, com o motivo) e resultado.json.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from time import perf_counter

import pandas as pd
import yaml

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))
import avaliacao_svo as av  # noqa: E402
import llm_cliente as lc  # noqa: E402
import extracao as rc  # noqa: E402
import svo_utils as su  # noqa: E402

C = rc.CHAVE
SEM_JUIZ = rc.SEM_JUIZ
PROMPT_LOCAL = RAIZ / "configs" / "prompts" / "recaptura_local.md"   # o prompt com que o modelo local foi treinado
OPCOES_DO_JUIZ = ("juiz_na_recaptura", "juiz_na_segunda_recaptura", "conferir_corrigidas")


def main():
    """Linha de comando: ``--entrada`` (amostra, sem gabarito) ou ``--conjunto`` (mede P/R/F1)."""
    sys.stdout.reconfigure(encoding="utf-8")
    executar()


def executar(argv=None):
    """Roda a extracao LLM com os argumentos da linha de comando (lista, ou ``sys.argv``) e devolve o
    resultado (o mesmo que vai para ``resultado.json``). Usado pela linha de comando e pelo notebook 04."""
    a, CFG = ler_argumentos(argv)
    if a.testar_modelo:
        r = lc.testar_modelo(a.testar_modelo)
        print(json.dumps(r, ensure_ascii=False))
        return r
    params = yaml.safe_load((RAIZ / "configs" / "params.yaml").read_text(encoding="utf-8"))
    prompts = rc.carregar_prompts(a.prompts)
    nlp = su.carregar_modelo()
    if a.entrada:
        return rodar(a, CFG, params, prompts, nlp, *carregar_amostra(a))
    return rodar(a, CFG, params, prompts, nlp, *carregar_conjunto(a, CFG, params, prompts))


def especificacao_padrao(CFG: dict) -> str:
    """``modo`` + ``modelo`` de ``params.extracao_llm`` -> especificacao do ``llm_cliente``
    (``nuvem`` -> ``nuvem:<modelo>``; ``local`` -> ``ollama:<modelo>``)."""
    prefixo = {"nuvem": "nuvem", "local": "ollama"}.get(CFG.get("modo", "nuvem"))
    if prefixo is None:
        raise ValueError(f"extracao_llm.modo deve ser nuvem ou local, nao {CFG.get('modo')!r}")
    return f"{prefixo}:{CFG.get('modelo', 'gemma4:31b@think')}"


def ler_argumentos(argv=None):
    """Argumentos com os padroes de ``params.extracao_llm``. Devolve ``(a, CFG)``.
    Sem ``argv`` le ``sys.argv``; o notebook 02 passa uma lista."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--conjunto", default="amostra_rede")
    ap.add_argument("--entrada", default=None,
                    help="pasta do notebook 01 (triplets.csv + posts.csv): roda sem gabarito, so gera as triplas")
    ap.add_argument("--saida", default=None)
    ap.add_argument("--testar-modelo", default=None, metavar="SPEC",
                    help="so testa o modelo (ex.: ollama:qwen3:8b): uma chamada curta, sem cache, e sai")
    CFG = yaml.safe_load((RAIZ / "configs" / "params.yaml").read_text(encoding="utf-8")).get("extracao_llm", {})
    ap.add_argument("--prompts", default=str(RAIZ / CFG.get("prompts", "configs/prompts")))
    padrao = especificacao_padrao(CFG)
    ap.add_argument("--extrator", default=CFG.get("extrator") or padrao)
    ap.add_argument("--juiz", default=CFG.get("juiz") or padrao)
    ap.add_argument("--think", default=CFG.get("think"))
    ap.add_argument("--reusar-recaptura", default=None)
    ap.add_argument("--ajustes", action="store_true",
                    help="regras de ajuste da captura (extracao.ajustar_captura) no extrator e na recaptura")
    ap.add_argument("--ajuste-no-longo", action="store_true",
                    help="liga a A4 (no longo -> nucleo): no de 'tipo + nome proprio' vira o nucleo")
    ap.add_argument("--corretor", action="store_true",
                    help="refletir e corrigir: a tripla reprovada volta a LLM com o motivo (corretor.md)")
    ap.add_argument("--triplas", default=None,
                    help="CSV de triplas do extrator; padrao: ultima avaliacao")
    ap.add_argument("--segunda-recaptura", action="store_true",
                    help="verbo-alvo ainda sem tripla aprovada volta uma vez a recaptura, com o motivo do juiz")
    ap.add_argument("--fila-completa", action="store_true",
                    help="verbos que ja tem tripla na rede tambem vao a recaptura (so relacoes novas)")
    ap.add_argument("--posts", default=None,
                    help="CSV com coluna post_id: restringe a execucao a esses posts")
    ap.add_argument("--corretor-modelo", default=None,
                    help="modelo do corretor (padrao: o do --extrator); permite combinar modelos por etapa")
    ap.add_argument("--paralelo", type=int, default=CFG.get("chamadas_em_paralelo", 1),
                    help="chamadas simultaneas por etapa (nuvem do Ollama: o limite do plano, ex. 3)")
    ap.add_argument("--sem-cache", action="store_true",
                    help="nao usa <saida>/cache_ollama.jsonl (padrao: cache ligado, retoma sem repagar chamadas)")
    ap.add_argument("--juiz-na-recaptura", action=argparse.BooleanOptionalAction, default=None,
                    help="o juiz le (ou nao) as triplas da 1a recaptura; padrao: extracao_llm.juiz_na_recaptura")
    ap.add_argument("--recaptura-local", default=CFG.get("recaptura_local"), metavar="SPEC",
                    help="modelo local da 1a recaptura (ex.: ollama:svo-recaptura-qwen2b:v1); vazio = o do --extrator")
    a = ap.parse_args(argv)
    if not a.testar_modelo and not a.saida:
        ap.error("--saida e obrigatorio")
    # padroes de params.extracao_llm: ajustes + A4
    a.ajustes = a.ajustes or bool(CFG.get("ajustes", False))
    a.ajuste_no_longo = a.ajuste_no_longo or bool(CFG.get("ajuste_no_longo", False))
    a.corretor = a.corretor or bool(CFG.get("corretor", False))
    a.segunda_recaptura = a.segunda_recaptura or bool(CFG.get("segunda_recaptura", False))
    if a.juiz_na_recaptura is not None:
        CFG["juiz_na_recaptura"] = a.juiz_na_recaptura
    for opcao in OPCOES_DO_JUIZ:
        if not isinstance(CFG.setdefault(opcao, True), bool):
            raise ValueError(f"extracao_llm.{opcao} deve ser true ou false, nao {CFG[opcao]!r}")
    a.recaptura_local = a.recaptura_local or None
    if a.recaptura_local and not a.recaptura_local.startswith("ollama:"):
        raise ValueError(f"extracao_llm.recaptura_local deve ser null ou ollama:<modelo>, nao {a.recaptura_local!r}")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    return a, CFG


def carregar_conjunto(a, CFG, params, prompts):
    """Gabarito (``--conjunto``): triplas do extrator, posts e gold, sem os posts de ``posts_fora_da_medida``."""
    AV = params["avaliacao"]
    if a.triplas:
        trip = pd.read_csv(a.triplas, dtype=str, keep_default_na=False)
    else:
        pasta = su.resolver_ultima_saida(RAIZ / "data" / "output", f"{a.conjunto}_triplas.csv")
        a.triplas = str((pasta / f"{a.conjunto}_triplas.csv").relative_to(RAIZ))
        trip = pd.read_csv(RAIZ / a.triplas, dtype=str, keep_default_na=False)
    gold = pd.read_csv(RAIZ / "data" / "gabaritos" / a.conjunto / AV["gold_arquivo"], dtype=str, keep_default_na=False)
    posts = pd.read_csv(RAIZ / "data" / "gabaritos" / a.conjunto / "posts.csv", dtype=str, keep_default_na=False)
    fora = {str(x) for x in CFG.get("posts_fora_da_medida", [])}
    posts = posts[posts.post_id.isin(gold.post_id) & ~posts.post_id.isin(fora)]
    if a.posts:
        posts = posts[posts.post_id.isin(set(pd.read_csv(a.posts, dtype=str).post_id))]
    ids = set(posts.post_id)
    trip, gold = trip[trip.post_id.isin(ids)], gold[gold.post_id.isin(ids)]
    return trip, posts, gold


def carregar_amostra(a):
    """Triplas e posts da pasta do notebook 01 (sem gabarito)."""
    pasta = Path(a.entrada)
    if not (pasta / "posts.csv").exists():
        raise FileNotFoundError(f"{pasta / 'posts.csv'} ausente: rode de novo o notebook 01 (ele salva os textos da amostra)")
    trip = pd.read_csv(pasta / "triplets.csv", dtype=str, keep_default_na=False)
    trip["verbo"] = trip["verbo_negado"]                 # a avaliacao e o fluxo usam o verbo com 'nao-'
    posts = pd.read_csv(pasta / "posts.csv", dtype=str, keep_default_na=False)
    if a.posts:
        posts = posts[posts.post_id.isin(set(pd.read_csv(a.posts, dtype=str).post_id))]
    trip = trip[trip.post_id.isin(set(posts.post_id))]
    a.triplas = str(pasta / "triplets.csv")
    return trip, posts, None


def iniciar(a, CFG, params, prompts, nlp, trip, posts, gold):
    """Estado da rodada. Cada etapa recebe o dicionario, acrescenta as chaves que produz e o devolve."""
    saida = Path(a.saida)
    saida.mkdir(parents=True, exist_ok=True)
    lc.ligar_cache(saida, not a.sem_cache)
    lc.zerar_uso()
    return {"a": a, "CFG": CFG, "params": params, "prompts": prompts, "nlp": nlp,
            "trip": trip, "posts": posts, "gold": gold, "tem_gold": gold is not None,
            "AV": params["avaliacao"], "G_CFG": params["grafo"], "ids": set(posts.post_id),
            "saida": saida, "t0": perf_counter()}


def etapa_fila(e):
    """Passo 1: triplas do extrator que entram na rede (com os ajustes, se ligados) e as sentencas da fila
    da recaptura (verbo sem tripla na rede)."""
    a, AV, trip = e["a"], e["AV"], e["trip"]
    for f in AV["flags_da_rede"]:
        if f not in trip:
            trip[f] = "False"
    e["contados"] = AV.get("nos_genericos_contados", [])   # `quem` conta na avaliacao
    e["rede_original"], e["rede"] = _rede_do_extrator(a, trip, e["nlp"], AV["flags_da_rede"], e["contados"])
    a.fila_completa = a.fila_completa or bool(e["CFG"].get("fila_inclui_verbos_com_tripla", False))
    sent = rc.sentencas_do_corpus(e["posts"], trip, AV["flags_da_rede"], e["nlp"], e["contados"],
                                  verbos_com_tripla=a.fila_completa,
                                  formas_verbais=e["CFG"].get("formas_verbais", {}),
                                  verbos_fora=e["CFG"].get("verbos_fora_da_fila", ()),
                                  exige_nome=e["CFG"].get("fila_exige_nome", False))
    sent.to_csv(e["saida"] / "sentencas.csv", index=False, encoding="utf-8")
    e["sent"] = sent
    e["fila"] = sent[sent["motivo"] != ""]
    return e


def etapa_recaptura(e):
    """Passo 2: a LLM recaptura as relacoes que faltam nas sentencas da fila (ou reusa a de uma rodada
    anterior, ``--reusar-recaptura``); depois os ajustes e as regras da rede."""
    lc.marcar_etapa("recaptura")
    rec, e["vazias_local"] = _recapturar(e["a"], e["fila"], e["prompts"], e["nlp"], e["ids"])
    e["segundos_recaptura"] = round(perf_counter() - e["t0"], 1)
    e["rec"] = _filtrar_recaptura(e["a"], rec, e["rede"], e["nlp"], e["contados"])
    return e


def etapa_juiz(e):
    """Passo 3: o juiz (LLM) aprova ou reprova as triplas do extrator e, com ``extracao_llm.juiz_na_recaptura``,
    as recapturadas (ver ``_julgar``)."""
    ext = e["rede"].assign(origem="extrator", sentenca_id="", motivo="")
    e["novas"] = e["rec"].assign(origem="recaptura")
    todas = pd.concat([ext, e["novas"]], ignore_index=True)
    e["juiz"] = _chat(e["a"], e["a"].juiz)
    lc.marcar_etapa("juiz")
    todas = todas.join(_julgar(e, todas))
    todas["casa"] = (av.rotular_extraidas(e["gold"], todas[C], e["AV"]["equivalencias"]).values
                     if e["tem_gold"] else False)
    e["sem_correcao"] = todas[todas["juiz_aprova"].astype(bool)]
    e["todas"] = todas
    rc.completar_metadados(todas, e["posts"]).to_csv(e["saida"] / "triplas_julgadas.csv", index=False, encoding="utf-8")   # salvo antes do corretor
    return e


def etapa_corretor(e):
    """Passos 4-5: as reprovadas voltam ao LLM com o motivo; as corrigidas entram com origem ``correcao``, depois
    de nova leitura do juiz se ``extracao_llm.conferir_corrigidas``. So roda com ``--corretor`` (``extracao_llm.corretor``)."""
    e["correcao"] = {}
    if e["a"].corretor:
        lc.marcar_etapa("corretor")
        e["todas"], e["correcao"] = _corrigir(e["a"], e["todas"], e["sent"], e["sem_correcao"], e["juiz"],
                                              e["prompts"], e["nlp"], e["contados"], e["gold"],
                                              e["AV"]["equivalencias"], e["saida"],
                                              e["CFG"].get("corretor_ignora_motivos", ()),
                                              e["CFG"].get("conferir_corrigidas", True))
    return e


def etapa_segunda_recaptura(e):
    """Passo 6: as sentencas com verbo-alvo ainda sem tripla aprovada voltam uma vez a recaptura, com as
    reprovadas e o motivo do juiz; as novas passam pelos ajustes, pelas regras e, com
    ``juiz_na_segunda_recaptura``, pelo juiz, e entram com origem ``recaptura2``. So roda com ``--segunda-recaptura`` (``extracao_llm.segunda_recaptura``)."""
    a = e["a"]
    e["fila2"], e["rec2"] = pd.DataFrame(), pd.DataFrame()
    if not a.segunda_recaptura:
        return e
    e["fila2"] = rc.fila_da_segunda_recaptura(e["sent"], e["todas"],
                                               e.get("CFG", {}).get("verbos_fora_da_fila", ()))
    if e["fila2"].empty:
        return e
    lc.marcar_etapa("segunda_recaptura")
    chat = _chat(a, a.extrator)
    rec = rc.recapturar_llm(chat, e["fila2"], e["prompts"]["recaptura"], e["nlp"], a.extrator)
    rec = _filtrar_recaptura(a, rec, e["rede"], e["nlp"], e["contados"])
    if len(rec):
        ja = set(map(tuple, e["todas"][C].values))
        rec = rec[[tuple(x) not in ja for x in rec[C].values]]
    if not len(rec):
        return e
    rec = rec.assign(origem="recaptura2")
    rec = rec.join(_julgar(e, rec))
    rec["casa"] = (av.rotular_extraidas(e["gold"], rec[C], e["AV"]["equivalencias"]).values
                   if e["tem_gold"] else False)
    e["rec2"] = rec
    e["todas"] = pd.concat([e["todas"], rec], ignore_index=True)
    return e


def etapa_final(e):
    """Saida: triplas finais (aprovadas pelo juiz). Sem gabarito, tambem a rede (``triplets_llm.csv``)."""
    e["final"] = e["todas"][e["todas"]["juiz_aprova"].astype(bool)]
    if not e["tem_gold"]:   # so a amostra vira rede (o notebook 03 resolve o triplets_llm.csv mais recente)
        G = e["G_CFG"]
        rede_llm = rc.triplas_para_rede(e["final"], e["posts"], G.get("aliases_persona", {}),
                                        G.get("unificar_persona", True))
        rede_llm.to_csv(e["saida"] / "triplets_llm.csv", index=False, encoding="utf-8")
    rc.completar_metadados(e["todas"], e["posts"]).to_csv(e["saida"] / "triplas_finais.csv", index=False, encoding="utf-8")
    return e


def etapa_resultado(e):
    """Grava ``resultado.json`` (com gabarito: P/R/F1 por estagio e ``nao_encontradas.csv``) e devolve o dicionario."""
    a, saida, AV = e["a"], e["saida"], e["AV"]
    comum = {"posts": len(e["ids"]), "prompts_versao": rc.versao_dos_prompts(e["prompts"]),
             "extrator": a.extrator, "juiz": a.juiz, "corretor_modelo": a.corretor_modelo or a.extrator,
             "recaptura_reusada": a.reusar_recaptura, "fila_completa": a.fila_completa, "posts_lista": a.posts,
             "triplas": a.triplas, "fila": len(e["fila"]), "segundos": round(perf_counter() - e["t0"], 1),
             "segundos_recaptura": e["segundos_recaptura"], "ajustes": a.ajustes,
             "ajuste_no_longo": a.ajuste_no_longo, "nos_genericos_contados": e["contados"],
             "segunda_recaptura": a.segunda_recaptura, "fila_segunda_recaptura": len(e.get("fila2", [])),
             "recapturadas_2": len(e.get("rec2", [])),
             **{o: e["CFG"].get(o, True) for o in OPCOES_DO_JUIZ},
             "triplas_sem_juiz": int((e["todas"]["juiz_resposta"] == SEM_JUIZ).sum()), "paralelo": a.paralelo,
             "recaptura_local": a.recaptura_local, "respostas_vazias_local": e.get("vazias_local", 0),
             "sem_resposta": lc.sem_resposta(), "uso_llm": lc.uso(), "consultas": lc.consultas()}
    if e["tem_gold"]:
        out, falt = _resultado_gold(comum, e["gold"], e["rede_original"], e["rede"], e["sem_correcao"],
                                    e["final"], e["todas"], e["correcao"], conjunto=a.conjunto,
                                    corretor=a.corretor, equivalencias=AV["equivalencias"],
                                    n_boot=e["CFG"].get("n_boot", 2000), seed=e["params"]["seed"])
        falt.to_csv(saida / "nao_encontradas.csv", index=False, encoding="utf-8")
    else:
        todas = e["todas"]
        out = {"entrada": a.entrada, **comum, "triplas_extrator_na_rede": len(e["rede_original"]),
               "recapturadas": int(len(e["novas"])), "corretor": a.corretor, "correcao": e["correcao"],
               "finais": {"triplas": len(e["final"]), **e["final"]["origem"].value_counts().to_dict()},
               "juiz_reprovou": {o: int((~g["juiz_aprova"].astype(bool)).sum()) for o, g in todas.groupby("origem")}}
    (saida / "resultado.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return out


def rodar(a, CFG, params, prompts, nlp, trip, posts, gold):
    """As etapas em sequencia (a mesma ordem que o notebook 02 mostra, uma por celula)."""
    e = iniciar(a, CFG, params, prompts, nlp, trip, posts, gold)
    for etapa in (etapa_fila, etapa_recaptura, etapa_juiz, etapa_corretor, etapa_segunda_recaptura, etapa_final):
        e = etapa(e)
    return etapa_resultado(e)


def _rede_do_extrator(a, trip, nlp, flags_da_rede, contados):
    """Triplas do extrator que entram na rede, antes e depois dos ajustes (``--ajustes``)."""
    rede = trip[av.na_visao_da_rede(trip, flags_da_rede, contados)].reset_index(drop=True)
    rede_original = rede.copy()
    if a.ajustes:
        rede, fica = rc.ajustar_captura(rede, nlp, no_longo=a.ajuste_no_longo)
        rede = rede[fica].drop_duplicates(C).reset_index(drop=True)
    return rede_original, rede


def _chat(a, spec):
    """Modelo de uma etapa. A resposta que nao vem vale ``rc.SEM_RESPOSTA``: no juiz, a tripla fica fora da rede."""
    chat = lc.chat_da_especificacao(spec, paralelo=a.paralelo, think=a.think)
    chat.sem_resposta = rc.SEM_RESPOSTA
    return chat


def _recapturar(a, fila, prompts, nlp, ids):
    """Recaptura das sentencas da fila pela LLM (``recaptura_local`` ou a do ``--extrator``), ou a de uma rodada
    anterior (``--reusar-recaptura``). Devolve as triplas e quantas respostas do modelo local vieram vazias."""
    if not a.reusar_recaptura and getattr(a, "recaptura_local", None):
        return _recapturar_local(a.recaptura_local, fila, nlp)
    if not a.reusar_recaptura:
        chat = _chat(a, a.extrator)
        return rc.recapturar_llm(chat, fila, prompts["recaptura"], nlp, a.extrator), 0
    rec = pd.read_csv(a.reusar_recaptura, dtype=str, keep_default_na=False)
    rec = rec[rec.post_id.isin(ids)][[c for c in rec.columns if not c.startswith(("juiz_", "casa"))]]
    if "origem" in rec:                       # triplas_finais.csv traz tambem as do extrator
        rec = rec[rec["origem"] == "recaptura"]
    return rec, 0


def _recapturar_local(spec, fila, nlp):
    """1a recaptura no modelo local, uma sentenca por vez. Se falta alguma resposta no cache, confere antes se o
    Ollama e o modelo estao prontos: a rodada para aqui, sem passar a recaptura para outro modelo."""
    chat = lc.chat_da_especificacao(spec, paralelo=1)
    chat.se_vazia = "NENHUMA"
    bloco = rc._ler_prompt_md(PROMPT_LOCAL.read_text(encoding="utf-8"))
    if not all(chat.no_cache(m, rc.MAX_RECAPTURA) for m in rc.mensagens_da_recaptura(bloco, fila)):
        lc.conferir_modelo_local(spec)
    return rc.recapturar_llm(chat, fila, bloco, nlp, spec), chat.vazias


def _filtrar_recaptura(a, rec, rede, nlp, contados):
    """Ajustes e regras da rede na recaptura; tira o que o extrator ja tem na rede."""
    if not len(rec):
        return rec
    if a.ajustes:
        rec, fica = rc.ajustar_captura(rec, nlp, no_longo=a.ajuste_no_longo)
        rec = rec[fica]
    rec = rec[rc.regras_da_rede(rec, contados)].drop_duplicates(C)
    if not len(rec):
        return rec
    na_rede = set(map(tuple, rede[C].values))
    return rec[[tuple(x) not in na_rede for x in rec[C].values]]


def _julgar(e, triplas):
    """Veredito de cada tripla (colunas de ``rc.julgar_llm``). A recapturada de uma etapa com o juiz desligado
    (``juiz_na_recaptura``, ``juiz_na_segunda_recaptura``) entra aprovada, com ``juiz_resposta`` igual a ``SEM_JUIZ``."""
    CFG = e.get("CFG", {})
    sem_juiz = [origem for origem, opcao in (("recaptura", "juiz_na_recaptura"),
                                             ("recaptura2", "juiz_na_segunda_recaptura")) if not CFG.get(opcao, True)]
    veredito = pd.DataFrame({"juiz_aprova": True, "juiz_motivo": "", "juiz_resposta": SEM_JUIZ}, index=triplas.index)
    a_julgar = triplas[~triplas["origem"].isin(sem_juiz)]
    if len(a_julgar):
        veredito.loc[a_julgar.index] = rc.julgar_llm(e["juiz"], a_julgar, e["prompts"]["juiz"])
    return veredito


def _corrigir(a, todas, sent, sem_correcao, juiz, prompts, nlp, contados, gold, equivalencias, saida,
              ignora_motivos=(), conferir=True):
    """Corretor nas reprovadas pelo juiz; as corrigidas aceitas (``conferir``: pelo juiz) entram em ``todas`` com origem ``correcao``.
    A reprovada com motivo de ``ignora_motivos`` (``rc.sem_conserto``) continua reprovada, sem chamada."""
    anterior = dict(zip(zip(sent.post_id, sent.texto), sent.texto_anterior))
    todas["contexto"] = [anterior.get((p, x), "") for p, x in zip(todas.post_id, todas.sentenca)]
    ja = set(map(tuple, sem_correcao[C].values))
    corretor = _chat(a, a.corretor_modelo or a.extrator)
    reprovadas = todas[~todas["juiz_aprova"].astype(bool)]
    if "juiz_resposta" in reprovadas:    # sem veredito nao ha o que corrigir
        reprovadas = reprovadas[reprovadas["juiz_resposta"] != rc.SEM_RESPOSTA]
    pula = rc.sem_conserto(reprovadas["juiz_motivo"], ignora_motivos)
    puladas = int(pula.sum())
    tent = rc.corrigir_reprovadas(corretor, juiz, reprovadas[~pula], prompts["corretor"],
                                  prompts["juiz"], nlp, ja, no_longo=a.ajuste_no_longo,
                                  nos_contados=contados, conferir=conferir)
    if not len(tent):
        return todas, {"puladas": puladas} if puladas else {}
    tent["casa"] = False
    ok = tent["acao"] == "corrigida"
    if ok.any() and gold is not None:
        tent.loc[ok, "casa"] = av.rotular_extraidas(gold, tent.loc[ok, C].reset_index(drop=True),
                                                    equivalencias).values
    tent.to_csv(saida / "correcoes.csv", index=False, encoding="utf-8")
    aprov = tent[tent["juiz_aprova"].astype(bool)]
    todas = pd.concat([todas, aprov.assign(origem="correcao")[
        [c for c in aprov.columns if c in todas.columns or c == "origem"]]], ignore_index=True)
    correcao = {"reprovadas": int(len(tent[tent["rodada"] == 1])),
                "puladas": puladas, "chamadas_corretor": len(tent), "acoes": tent["acao"].value_counts().to_dict(),
                "aprovadas": len(aprov), "aprovadas_certas": int(aprov["casa"].astype(bool).sum())}
    return todas, correcao


def _resultado_gold(comum, gold, rede_original, rede, sem_correcao, final, todas, correcao, *,
                    conjunto, corretor, equivalencias, n_boot, seed):
    """P/R/F1 de cada estagio contra o gold, comparacao antes x depois e o gold que faltou (com o motivo)."""
    eq = equivalencias
    det_base = av.casar_triplas(gold, rede_original[C], eq)
    det = av.casar_triplas(gold, final[C], eq)
    cmp = av.comparar_versoes(det_base, det, n_boot=n_boot, seed=seed)
    falt = det[(det.gold_verbo != "") & ~det.match_generoso].copy()
    fv = final.groupby("post_id")["verbo"].apply(set).to_dict()
    falt["motivo"] = ["agente implicito" if s == "[agente implícito]" else
                      ("no diferente" if v in fv.get(p, set()) else "verbo nao achado")
                      for p, s, v in zip(falt.post_id, falt.gold_sujeito, falt.gold_verbo)]
    G = int((gold.verbo != "").sum())
    out = {"conjunto": conjunto, "gold": G, **comum,
           "antes": _prf(det_base, len(rede_original)),
           "so_ajustes_sem_llm": _prf(av.casar_triplas(gold, rede[C], eq), len(rede)),
           "depois": _prf(det, len(final), certas=int(det.match_generoso.sum())),
           "sem_correcao": _prf(av.casar_triplas(gold, sem_correcao[C], eq), len(sem_correcao)),
           "corretor": corretor, "correcao": correcao,
           "juiz_extrator": _contagem_do_juiz(todas[todas.origem == "extrator"]),
           "juiz_recaptura": _contagem_do_juiz(todas[todas.origem == "recaptura"]),
           "nao_encontradas": falt["motivo"].value_counts().to_dict(), **cmp}
    return out, falt


def _prf(det, n_triplas, **extra):
    """Precisao, recall e F1 (criterio generoso) de um pareamento ``casar_triplas``."""
    r = av.resumo_avaliacao(det).set_index("criterio").loc["generoso"]
    return {"triplas": n_triplas, **extra, "precisao": r["precisao"], "recall": r["recall"], "f1": r["f1"]}


def _contagem_do_juiz(df):
    """Acertos e erros do juiz contra o gold (``casa``)."""
    y, d = df["casa"].astype(bool), df["juiz_aprova"].astype(bool)
    return {"triplas": len(df), "certas": int(y.sum()), "aprova_certa": int((y & d).sum()),
            "reprova_certa": int((y & ~d).sum()), "reprova_errada": int((~y & ~d).sum()),
            "aprova_errada": int((~y & d).sum())}


if __name__ == "__main__":
    main()
