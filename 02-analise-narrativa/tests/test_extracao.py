"""Testes da recaptura por sentenca (chat e router falsos; usa o pt_core_news_lg)."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import extracao as rc  # noqa: E402

FLAGS = ["objeto_via_fallback"]


@pytest.fixture(scope="module")
def nlp():
    import svo_utils as su
    return su.carregar_modelo()


POST = "Assinei o convênio com a prefeitura. Contrataremos novos médicos para o hospital. Bora que bora!"


def _triplas():
    return pd.DataFrame([
        {"post_id": "p1", "sujeito_no": "eu", "verbo": "assinar", "objeto_no": "convênio",
         "sentenca": "Assinei o convênio com a prefeitura.", "objeto_via_fallback": "False"},
        {"post_id": "p1", "sujeito_no": "eu", "verbo": "assinar", "objeto_no": "prefeitura",
         "sentenca": "Assinei o convênio com a prefeitura.", "objeto_via_fallback": "True"},
    ])


def test_sentencas_tem_chave_ligada_ao_post_e_motivo(nlp):
    s = rc.sentencas_do_corpus(pd.DataFrame([{"post_id": "p1", "message": POST}]), _triplas(), FLAGS, nlp)
    assert s["sentenca_id"].tolist()[:2] == ["p1_001", "p1_002"] and (s["post_id"] == "p1").all()
    primeira = s.iloc[0]
    assert primeira["n_triplas"] == 2 and primeira["n_na_rede"] == 1 and primeira["motivo"] == ""
    segunda = s.iloc[1]
    assert segunda["motivo"] == "a" and "contratar" in segunda["verbos_alvo"]
    assert segunda["texto_anterior"] == "Assinei o convênio com a prefeitura."


def test_i5_fila_completa_inclui_verbo_que_ja_tem_tripla_na_rede(nlp):
    posts = pd.DataFrame([{"post_id": "p1", "message": POST}])
    padrao = rc.sentencas_do_corpus(posts, _triplas(), FLAGS, nlp).iloc[0]
    assert padrao["motivo"] == "" and padrao["verbos_alvo"] == []
    s = rc.sentencas_do_corpus(posts, _triplas(), FLAGS, nlp, verbos_com_tripla=True).iloc[0]
    assert s["motivo"] == "d" and s["verbos_alvo"] == ["assinar"]
    assert ("eu", "assinar", "convênio") in s["triplas_svo"]        # a LLM ve o que ja existe
    segunda = rc.sentencas_do_corpus(posts, _triplas(), FLAGS, nlp, verbos_com_tripla=True).iloc[1]
    assert segunda["motivo"] == "a"                                  # os outros motivos nao mudam


class ChatFalso:
    paralelo = 1

    def __init__(self, resposta):
        self.resposta, self.vistos = resposta, []

    def chat(self, msgs, max_novos=0):
        self.vistos.append(msgs)
        return self.resposta


BLOCO = {"instrucao": "I", "entrada": "Anterior: {contexto}\nFrase: {sentenca}\nVerbos: {verbos}\nJá: {ja_extraidas}",
         "exemplos": []}


def test_recapturar_llm_uma_chamada_por_sentenca_so_verbos_alvo(nlp):
    s = rc.sentencas_do_corpus(pd.DataFrame([{"post_id": "p1", "message": POST}]), _triplas(), FLAGS, nlp)
    fila = s[s["motivo"] != ""]
    chat = ChatFalso("(nós; contratar; novos médicos)\n(eu; assinar; prefeitura)")
    r = rc.recapturar_llm(chat, fila, BLOCO, nlp, "falso")
    assert len(chat.vistos) == len(fila)                      # uma chamada por sentenca
    assert "Verbos: Contrataremos" in chat.vistos[0][-1]["content"] or "contrataremos" in chat.vistos[0][-1]["content"].lower()
    contratar = r[r["verbo"] == "contratar"]
    assert list(zip(contratar.sujeito_no, contratar.objeto_no)) == [("nós", "médico")]
    assert (contratar["sentenca_id"] == "p1_002").all() and (contratar["post_id"] == "p1").all()
    assert not (r["verbo"] == "assinar").any()                # verbo que nao e alvo e descartado


def test_ler_veredito_pass_fail_e_lixo():
    assert rc.ler_veredito("PASS") == (True, "")
    assert rc.ler_veredito("FAIL: 'no Recife' é lugar.") == (False, "'no Recife' é lugar.")
    assert rc.ler_veredito("talvez")[0] is False


def test_julgar_llm_uma_chamada_por_tripla():
    chat = ChatFalso("FAIL: lugar")
    bloco = {"instrucao": "I", "entrada": "Frase: {sentenca}\n({sujeito_no}; {verbo}; {objeto_no})", "exemplos": []}
    t = pd.DataFrame([{"sentenca": "s", "sujeito_no": "a", "verbo": "v", "objeto_no": "o"}] * 2)
    j = rc.julgar_llm(chat, t, bloco)
    assert len(chat.vistos) == 2 and not j["juiz_aprova"].any() and (j["juiz_motivo"] == "lugar").all()


def test_regras_da_rede_tiram_no_generico_e_locucao_das_recapturadas():
    t = pd.DataFrame([{"sujeito_no": "que", "verbo": "mudar", "objeto_no": "pernambuco"},
                      {"sujeito_no": "nós", "verbo": "fazer", "objeto_no": "parte"},
                      {"sujeito_no": "nós", "verbo": "contratar", "objeto_no": "médico"}])
    assert rc.regras_da_rede(t).tolist() == [False, False, True]


def test_tripla_de_outro_parser_liga_a_sentenca_que_a_contem():
    textos = ["Hoje é dia de festa.", "Eu fui ao Alto do Moura e comi bode."]
    trip = pd.Series(["Eu fui ao Alto do Moura e comi bode.", "Hoje é dia de festa. Eu fui ao Alto do Moura",
                      "Frase que não existe."])
    # a 2a contem a sentenca 0 inteira (e so um pedaco da 1): liga a 0
    assert rc._sentenca_de_cada_tripla(trip, textos).tolist() == [1, 0, -1]


def test_ajustar_captura_pronome_autolaco_participio_no_longo_valor_e_se(nlp):
    t = pd.DataFrame([
        {"sujeito_no": "eu", "verbo": "amar", "objeto_no": "tu"},
        {"sujeito_no": "eu", "verbo": "despedir", "objeto_no": "eu"},
        {"sujeito_no": "[agente implícito]", "verbo": "firmado", "objeto_no": "parceria"},
        {"sujeito_no": "colégio estadual indígena dom josé brandão de castro", "verbo": "valorizar", "objeto_no": "cultura"},
        {"sujeito_no": "governo", "verbo": "investir", "objeto_no": "r$39,5"},
        {"sujeito_no": "se", "verbo": "nao-ver", "objeto_no": "padrão"},
        {"sujeito_no": "orçamento democrático da paraíba", "verbo": "dar", "objeto_no": "resposta"},
    ])
    a, fica = rc.ajustar_captura(t, nlp, no_longo=True)
    assert a.loc[0, "objeto_no"] == "você"
    assert a.loc[2, "verbo"] == "firmar"
    assert a.loc[3, "sujeito_no"] == "colégio"
    assert a.loc[4, "objeto_no"] == "r$"
    assert a.loc[6, "sujeito_no"] == "orçamento democrático da paraíba"   # 4 palavras: fica inteiro
    assert fica.tolist() == [True, False, True, True, True, False, True]


def test_ajustar_captura_a7_a_gente_vira_nos_mas_vocativo_e_pessoas_ficam():
    t = pd.DataFrame([
        {"sujeito_no": "gente", "verbo": "proteger", "objeto_no": "pessoa", "sujeito": "a gente",
         "objeto": "as pessoas", "sentenca": "É assim que a gente protege as pessoas."},
        {"sujeito_no": "trabalho", "verbo": "seguir", "objeto_no": "gente", "sujeito": "o trabalho",
         "objeto": "minha gente", "sentenca": "O trabalho segue firme, minha gente!"},
        {"sujeito_no": "obra", "verbo": "cuidar", "objeto_no": "gente", "sujeito": "obra",
         "objeto": "de gente", "sentenca": "Obra vem é pra cuidar de gente."},
        # recaptura: o LLM escreve so 'gente'; decide a sentenca
        {"sujeito_no": "gente", "verbo": "alcançar", "objeto_no": "recorde", "sujeito_llm": "gente",
         "objeto_llm": "recordes", "sentenca": "Mais apoio e novos recordes para gente alcançar."},
        {"sujeito_no": "trabalho", "verbo": "cuidar", "objeto_no": "gente", "sujeito_llm": "trabalho",
         "objeto_llm": "gente", "sentenca": "Um trabalho sério para cuidar da nossa gente."},
    ])
    a, fica = rc.ajustar_captura(t)
    assert a["sujeito_no"].tolist()[0] == "nós" and a["sujeito_no"].tolist()[3] == "nós"
    assert a["objeto_no"].tolist()[1:3] == ["gente", "gente"] and a.loc[4, "objeto_no"] == "gente"
    assert fica.all()


def test_quem_conta_na_avaliacao_mas_o_resto_do_generico_nao():
    import avaliacao_svo as av
    t = pd.DataFrame([
        {"sujeito_no": "quem", "verbo": "proteger", "objeto_no": "gente", "no_generico_sujeito": "True",
         "no_generico_objeto": "False", "objeto_via_fallback": "False"},
        {"sujeito_no": "quem", "verbo": "pagar", "objeto_no": "valor", "no_generico_sujeito": "True",
         "no_generico_objeto": "False", "objeto_via_fallback": "True"},
        {"sujeito_no": "isso", "verbo": "mudar", "objeto_no": "vida", "no_generico_sujeito": "True",
         "no_generico_objeto": "False", "objeto_via_fallback": "False"},
    ])
    flags = ["objeto_via_fallback", "no_generico_sujeito", "no_generico_objeto"]
    assert av.na_visao_da_rede(t, flags).tolist() == [False, False, False]
    assert av.na_visao_da_rede(t, flags, ["quem"]).tolist() == [True, False, False]   # fallback ainda exclui
    assert rc.regras_da_rede(t, ["quem"]).tolist() == [True, True, False]
    assert rc.regras_da_rede(t).tolist() == [False, False, False]


class ChatSequencia:
    paralelo = 1

    def __init__(self, respostas):
        self.respostas, self.vistos = list(respostas), []

    def chat(self, msgs, max_novos=0):
        self.vistos.append(msgs)
        return self.respostas.pop(0)


def test_corrigir_reprovadas_corrige_rejulga_e_descarta(nlp):
    rep = pd.DataFrame([
        {"post_id": "p1", "sentenca": "Contrataremos novos médicos para o hospital.", "sujeito_no": "hospital",
         "verbo": "contratar", "objeto_no": "médico", "juiz_motivo": "sujeito trocado", "origem": "extrator"},
        {"post_id": "p1", "sentenca": "Foi um dia de festa.", "sujeito_no": "dia", "verbo": "ser",
         "objeto_no": "festa", "juiz_motivo": "ligação", "origem": "recaptura"},
    ])
    bloco_c = {"instrucao": "C", "entrada": "{contexto}|{sentenca}|({sujeito_no}; {verbo}; {objeto_no})|{motivo}",
               "exemplos": []}
    bloco_j = {"instrucao": "J", "entrada": "{sentenca} ({sujeito_no}; {verbo}; {objeto_no})", "exemplos": []}
    corretor = ChatSequencia(["(nós; contratar; médicos)", "DESCARTAR"])
    juiz = ChatSequencia(["PASS"])
    ja = set()
    r = rc.corrigir_reprovadas(corretor, juiz, rep, bloco_c, bloco_j, nlp, ja)
    assert r["acao"].tolist() == ["corrigida", "descartar"]
    assert r.iloc[0][["sujeito_no", "verbo", "objeto_no"]].tolist() == ["nós", "contratar", "médico"]
    assert bool(r.iloc[0]["juiz_aprova"]) and ("p1", "nós", "contratar", "médico") in ja
    assert "sujeito trocado" in corretor.vistos[0][-1]["content"] and len(juiz.vistos) == 1


def test_corrigir_reprovadas_segunda_rodada_com_novo_motivo(nlp):
    rep = pd.DataFrame([{"post_id": "p1", "sentenca": "Contrataremos novos médicos para o hospital.",
                         "sujeito_no": "hospital", "verbo": "contratar", "objeto_no": "médico",
                         "juiz_motivo": "sujeito trocado"}])
    bloco = {"instrucao": "X", "entrada": "{sentenca}|{sujeito_no}|{objeto_no}|{motivo}", "exemplos": []}
    corretor = ChatSequencia(["(eu; contratar; médico)", "(nós; contratar; médico)"])
    juiz = ChatSequencia(["FAIL: eu x nós", "PASS"])
    bloco_j = {"instrucao": "J", "entrada": "{sentenca} ({sujeito_no}; {verbo}; {objeto_no})", "exemplos": []}
    r = rc.corrigir_reprovadas(corretor, juiz, rep, bloco, bloco_j, nlp, set(), rodadas=2)
    assert r["rodada"].tolist() == [1, 2] and r["juiz_aprova"].tolist() == [False, True]
    assert "eu x nós" in corretor.vistos[1][-1]["content"]


def test_acao_da_correcao_na_ordem_das_regras():
    orig = {"sujeito_no": "hospital", "verbo": "contratar", "objeto_no": "médico"}

    def acao(s, v, o, nas_regras=True, repetida=False):
        return rc._acao_da_correcao(orig, {"sujeito_no": s, "verbo": v, "objeto_no": o}, nas_regras, repetida)

    assert acao("nós", "nao-contratar", "médico") == "corrigida"          # a negacao nao muda o verbo
    assert acao("nós", "assinar", "médico", nas_regras=False, repetida=True) == "verbo_diferente"
    assert acao("hospital", "contratar", "médico", nas_regras=False) == "igual"
    assert acao("nós", "contratar", "médico", nas_regras=False, repetida=True) == "fora_das_regras"
    assert acao("nós", "contratar", "médico", repetida=True) == "duplicada"


def test_ler_triplas_geradas_aceita_parenteses_e_ponto_e_virgula_e_ignora_lixo():
    texto = "(eu; assinar; convênio)\nOrçamento; dar; respostas;\n- (nós; entregar; escola).\nNENHUMA\n(a; b)\n(eu; assinar; convênio)"
    assert rc.ler_triplas_geradas(texto) == [("eu", "assinar", "convênio"), ("Orçamento", "dar", "respostas"),
                                            ("nós", "entregar", "escola")]


class _NlpFalso:
    def __call__(self, texto):
        class T:
            lemma_ = {"entregou": "entregar"}.get(texto, texto)
        return [T()]


def test_normalizar_verbo_infinitivo_negacao_e_forma_flexionada():
    nlp = _NlpFalso()
    assert rc.normalizar_verbo("Entregar", nlp) == "entregar"
    assert rc.normalizar_verbo("não conhecer", nlp) == "nao-conhecer"
    assert rc.normalizar_verbo("nao-ter", nlp) == "nao-ter"
    assert rc.normalizar_verbo("entregou", nlp) == "entregar"


def test_normalizar_no_usa_a_regra_do_no_do_extrator(nlp):
    import svo_utils as su
    doc = su.analisar("Próxima semana, entregaremos mais 11 leitos pediátricos no Hospital da Criança.", nlp)
    assert rc.normalizar_no("11 leitos pediátricos", doc, nlp) == "leito"
    assert rc.normalizar_no("Nós", doc, nlp) == "nós"
    assert rc.normalizar_no("[agente implícito]", doc, nlp) == "[agente implícito]"


def test_params_extracao_llm_e_os_prompts_por_etapa():
    import yaml
    raiz = Path(__file__).resolve().parents[1]
    params = yaml.safe_load((raiz / "configs" / "params.yaml").read_text(encoding="utf-8"))
    fb = params["extracao_llm"]
    assert fb["modo"] == "nuvem" and fb["modelo"] == "gemma4:31b@think" and fb["corretor"] and fb["n_boot"] > 0
    prompts = rc.carregar_prompts(raiz / fb["prompts"])
    assert set(prompts) == {"recaptura", "juiz", "corretor"}
    for bloco in prompts.values():
        assert {"instrucao", "entrada", "exemplos", "versao"} <= set(bloco)
    assert rc.versao_dos_prompts(prompts) == prompts["juiz"]["versao"]


def test_triplas_para_rede_tem_o_formato_do_notebook_01_e_a_persona():
    final = pd.DataFrame([
        {"post_id": "p1", "sujeito_no": "eu", "verbo": "nao-assinar", "objeto_no": "convênio", "sujeito": "",
         "objeto": "o convênio", "sujeito_oculto": "True", "origem": "extrator", "sentenca": "Não assinei o convênio."},
        {"post_id": "p1", "sujeito_no": "governo", "verbo": "entregar", "objeto_no": "2024", "sujeito_llm": "O governo",
         "objeto_llm": "2024", "origem": "recaptura", "sentenca": "O governo entregou em 2024."},
    ])
    posts = pd.DataFrame([{"post_id": "p1", "governador": "Raquel Lyra", "message": "x"}])
    r = rc.triplas_para_rede(final, posts, {"Raquel Lyra": ["Raquel"]})
    assert list(r.columns) == rc.COLUNAS_TRIPLETS
    assert r.loc[0, "sujeito_rede"] == "persona:raquellyra" and r.loc[0, "verbo"] == "assinar"
    assert r.loc[0, "verbo_negado"] == "nao-assinar" and bool(r.loc[0, "negacao"]) and bool(r.loc[0, "sujeito_oculto"])
    assert r.loc[1, "sujeito"] == "O governo" and bool(r.loc[1, "no_temporal_objeto"]) and not r.loc[1, "sujeito_oculto"]
    assert r["governador"].tolist() == ["Raquel Lyra"] * 2


def test_completar_metadados_preenche_pelo_post_sem_apagar_o_que_ja_existe():
    t = pd.DataFrame([{"post_id": "p1", "governador": "Raquel Lyra", "data": "2023-01-24 01:26:00"},
                      {"post_id": "p2", "governador": None, "data": ""}])
    posts = pd.DataFrame([{"post_id": "p1", "governador": "Raquel Lyra", "data": "2023-01-24 01:26:00", "uf": "PE"},
                          {"post_id": "p2", "governador": "Raquel Lyra", "data": "2024-02-01 10:00:00", "uf": "PE"}])
    antes = t.copy(deep=True)
    r = rc.completar_metadados(t, posts)
    assert r["data"].tolist() == ["2023-01-24 01:26:00", "2024-02-01 10:00:00"]
    assert r["governador"].tolist() == ["Raquel Lyra"] * 2 and r["uf"].tolist() == ["PE"] * 2
    assert t.equals(antes)
    # gabarito: posts sem as colunas (ou sem o post) nao apagam os valores do extrator
    assert rc.completar_metadados(t, posts[["post_id"]]).equals(t)
    assert rc.completar_metadados(t, posts[posts.post_id == "p2"])["data"].iloc[0] == "2023-01-24 01:26:00"


def _df(linhas):
    return pd.DataFrame([{"sujeito_no": s, "verbo": v, "objeto_no": o, "sentenca": f} for s, v, o, f in linhas])


def test_a8_descarta_objeto_que_e_infinitivo(nlp):
    t = _df([("pernambuco", "merecer", "crescer", "Pernambuco merece crescer e continuar avançando."),
             ("pernambuco", "merecer", "continuar", "Pernambuco merece crescer e continuar avançando."),
             ("nós", "ver", "lugar", "Nós vimos o lugar."),
             ("nós", "oferecer", "jantar", "Oferecemos um jantar aos voluntários.")])
    _, fica = rc.ajustar_captura(t, nlp)
    assert fica.tolist() == [False, False, True, True]


def test_a5_valor_vira_a_escala(nlp):
    t = _df([("nós", "investir", "r$", "Investimos R$ 10 milhões na obra."),
             ("estado", "receber", "r$", "O estado recebeu R$ 1,2 bilhão."),
             ("nós", "pagar", "r$", "Pagamos R$ 39,5 por item."),
             ("nós", "pagar", "r$", "Pagamos R$ 10 mil hoje e R$ 2 milhões amanhã.")])
    aj, _ = rc.ajustar_captura(t, nlp)
    assert aj["objeto_no"].tolist() == ["milhão", "bilhão", "r$", "r$"]   # dois valores: nao adivinha


def test_a5_usa_o_sintagma_do_llm_antes_da_sentenca(nlp):
    t = _df([("proprietário", "receber", "r$", "Cada um recebe R$ 2 mil e paga R$ 1 milhão.")])
    t["objeto_llm"] = ["R$ 2 mil"]
    aj, _ = rc.ajustar_captura(t, nlp)
    assert aj.loc[0, "objeto_no"] == "mil"


def _triplas_vazias():
    return pd.DataFrame(columns=["post_id", "sujeito_no", "verbo", "objeto_no", "sentenca", "objeto_via_fallback"])


FORMAS = {"desejo": "desejar", "conhece": "conhecer", "titular": "titular"}


def test_forma_verbal_lida_como_substantivo_vira_alvo(nlp):
    # casos reais da amostra: "desejo" (NOUN), "CONHECE" (PROPN), "titular" (ADJ) nunca entravam na fila
    msg = ("Hoje mais ainda, @amiga, desejo a você muita paz, amor e felicidades. VOCÊ CONHECE o projeto? "
           "E que honra poder titular hoje 10 novos patrimônios vivos.")
    s = rc.sentencas_do_corpus(pd.DataFrame([{"post_id": "p1", "message": msg}]), _triplas_vazias(), FLAGS, nlp,
                               formas_verbais=FORMAS)
    assert "desejar" in s.loc[0, "verbos_alvo"] and s.loc[0, "motivo"] == "a"
    assert "conhecer" in s.loc[1, "verbos_alvo"]
    assert "titular" in s.loc[2, "verbos_alvo"]


def test_substantivo_comum_depois_de_determinante_nao_vira_alvo(nlp):
    msg = "O desejo do povo é claro. O titular da pasta chegou."
    s = rc.sentencas_do_corpus(pd.DataFrame([{"post_id": "p1", "message": msg}]), _triplas_vazias(), FLAGS, nlp,
                               formas_verbais=FORMAS)
    assert "desejar" not in s.loc[0, "verbos_alvo"] and "titular" not in s.loc[1, "verbos_alvo"]


def test_verbo_com_lema_sem_infinitivo_usa_a_forma_listada(nlp):
    s = rc.sentencas_do_corpus(pd.DataFrame([{"post_id": "p1", "message": "Desejo a todos muita paz."}]),
                               _triplas_vazias(), FLAGS, nlp, formas_verbais=FORMAS)
    assert s.loc[0, "verbos_alvo"] == ["desejar"]


# ---------------------------------------------------------------- menos chamadas: fila e corretor

VERBOS_FORA = ["ser", "estar", "ficar", "ir", "vir", "poder", "dever"]


def _fila(nlp, texto, **opcoes):
    posts = pd.DataFrame([{"post_id": "p1", "message": texto}])
    return rc.sentencas_do_corpus(posts, _triplas().iloc[:0], FLAGS, nlp, **opcoes)


def test_filtro_tira_sentenca_sem_nome(nlp):
    assert _fila(nlp, "Seguimos trabalhando!").iloc[0]["motivo"] == "a"
    assert _fila(nlp, "Seguimos trabalhando!", exige_nome=True).iloc[0]["motivo"] == ""
    assert _fila(nlp, "Entregamos a escola.", exige_nome=True).iloc[0]["motivo"] == "a"


def test_filtro_tira_sentenca_so_com_verbos_da_lista(nlp):
    texto = "A equipe ficou feliz com a festa."
    assert _fila(nlp, texto).iloc[0]["verbos_alvo"] == ["ficar"]
    assert _fila(nlp, texto, verbos_fora=VERBOS_FORA).iloc[0]["motivo"] == ""


def test_filtro_nao_muda_sentenca_mista(nlp):
    texto = "A equipe ficou feliz e entregou a escola."
    sem, com = _fila(nlp, texto).iloc[0], _fila(nlp, texto, verbos_fora=VERBOS_FORA, exige_nome=True).iloc[0]
    assert com["verbos_alvo"] == ["entregar", "ficar"] and com["motivo"] == "a"
    for coluna in ("motivo", "verbos_alvo", "formas_alvo"):
        assert com[coluna] == sem[coluna]


def test_filtro_desligado_e_o_padrao(nlp):
    texto = POST + " Vamos juntos! A equipe ficou feliz com a festa."
    pd.testing.assert_frame_equal(_fila(nlp, texto), _fila(nlp, texto, verbos_fora=[], exige_nome=False))
    assert (_fila(nlp, texto)["motivo"] == "a").sum() >= 3


def test_segunda_fila_pula_so_verbos_da_lista():
    texto = "A equipe ficou feliz e entregou a escola."
    sent = pd.DataFrame([{"sentenca_id": "p1_001", "post_id": "p1", "texto": texto, "triplas_svo": [],
                          "verbos_alvo": ["entregar", "ficar"], "formas_alvo": ["ficou", "entregou"], "motivo": "a"}])
    todas = pd.DataFrame([{"post_id": "p1", "sujeito_no": "equipe", "verbo": "entregar", "objeto_no": "escola",
                           "sentenca": texto, "juiz_aprova": True, "juiz_motivo": ""}])
    assert rc.fila_da_segunda_recaptura(sent, todas).iloc[0]["verbos_alvo"] == ["ficar"]
    assert rc.fila_da_segunda_recaptura(sent, todas, verbos_fora=VERBOS_FORA).empty
    todas["juiz_aprova"] = False       # `entregar` descoberto: a sentenca volta com os dois verbos
    r = rc.fila_da_segunda_recaptura(sent, todas, verbos_fora=VERBOS_FORA)
    assert r.iloc[0]["verbos_alvo"] == ["entregar", "ficar"]

def test_lista_nula_no_yaml_vale_como_vazia(nlp):
    # chave sem valor no params.yaml chega como None
    texto = "A equipe ficou feliz com a festa."
    pd.testing.assert_frame_equal(_fila(nlp, texto, verbos_fora=None), _fila(nlp, texto))
    sent = _fila(nlp, texto)
    todas = pd.DataFrame([{"post_id": "p2", "sujeito_no": "a", "verbo": "b", "objeto_no": "c", "sentenca": "",
                           "juiz_aprova": True, "juiz_motivo": ""}])
    assert rc.fila_da_segunda_recaptura(sent, todas, verbos_fora=None).iloc[0]["verbos_alvo"] == ["ficar"]


def test_sem_conserto():
    import yaml
    params = yaml.safe_load((Path(rc.__file__).parent / "configs" / "params.yaml").read_text(encoding="utf-8"))
    padroes = params["extracao_llm"]["corretor_ignora_motivos"]
    casos = {"'correr risco' é locução.": True, "o trecho é crédito.": True, "'Fazer história' é LOCUÇÃO.": True,
             "o verbo 'virar' é de transformação com predicativo.": True,
             "o infinitivo é comentário genérico ou impessoal.": True,
             "o objeto é crédito, não linha.": False, "o sujeito é eu, não orgulho.": False,
             "o sujeito é sujeito do verbo ser e o verbo da tripla é predicativo.": False, "": False}
    motivos = pd.Series(list(casos), index=range(5, 5 + len(casos)))
    r = rc.sem_conserto(motivos, padroes)
    assert r.tolist() == list(casos.values()) and r.index.equals(motivos.index)
    assert not rc.sem_conserto(motivos, []).any()
