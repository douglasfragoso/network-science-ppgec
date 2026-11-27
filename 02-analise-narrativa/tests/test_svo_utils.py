"""Regressao da extracao SVO.

Os valores esperados dependem do parser pt_core_news_lg-3.8.0. Se uma
divergencia for linguisticamente aceitavel (ex: lema alternativo), ajuste o
esperado e documente aqui; se for erro do parser, marque xfail com o motivo.
"""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import svo_utils as su  # noqa: E402


@pytest.fixture(scope="session")
def nlp():
    return su.carregar_modelo("pt_core_news_lg")


def _uma(texto, nlp):
    triplas = su.extrair_svos_pt(texto, nlp)
    assert len(triplas) >= 1, f"nenhuma tripla em: {texto!r}"
    return triplas[0]


def test_campos_da_tripla(nlp):
    t = _uma("O governo federal aumentou os impostos.", nlp)
    assert set(t) == {
        "sujeito", "sujeito_no", "verbo", "verbo_negado", "objeto", "objeto_no",
        "objeto_valor", "objeto_finalidade", "objeto_tipo_ordem",
        "ner_sujeito", "ner_objeto", "sentenca", "negacao", "voz_passiva",
        "objeto_via_fallback", "objeto_regido", "sujeitos_multiplos", "objetos_multiplos",
        "no_generico_sujeito", "no_generico_objeto", "locucao_verbal",
        "sujeito_oculto", "sujeito_herdado", "no_temporal_sujeito", "no_temporal_objeto",
        "no_nao_entidade_sujeito", "no_nao_entidade_objeto",
    }


def test_detalhes_do_objeto_preservam_montante_e_tipo(nlp):
    valor23 = _uma("O governo investiu R$ 23 milhões.", nlp)
    valor54 = _uma("O governo investiu R$ 54 milhões.", nlp)
    assert valor23["objeto_no"] == valor54["objeto_no"] == "r$"
    assert valor23["objeto_valor"] == "r$ 23 milhões"
    assert valor54["objeto_valor"] == "r$ 54 milhões"
    ordem = _uma("Assinamos a ordem de serviço.", nlp)
    assert ordem["objeto_no"] == "ordem"
    assert ordem["objeto_tipo_ordem"] == "ordem de serviço"
    assert su.detalhes_objeto("r$ 23 milhões para equipar escolas")[:2] == (
        "r$ 23 milhões", "para equipar escolas")


def test_ativa_simples(nlp):
    t = _uma("O governo federal aumentou os impostos.", nlp)
    assert t["sujeito"] == "o governo federal"
    assert t["sujeito_no"] == "governo"
    assert t["verbo"] == "aumentar"
    assert t["verbo_negado"] == "aumentar"
    assert t["objeto_no"] == "imposto"
    assert t["voz_passiva"] is False
    assert t["negacao"] is False
    assert t["objeto_via_fallback"] is False
    assert t["sujeitos_multiplos"] is False
    assert t["objetos_multiplos"] is False


def test_objeto_via_fallback(nlp):
    # "trabalhar" nao tem objeto direto; "durante a madrugada" e um obl
    # (adjunto temporal) que vira objeto pelo fallback.
    t = _uma("O governo trabalhou durante a madrugada.", nlp)
    assert t["objeto"] == "durante a madrugada"
    assert t["objeto_no"] == "madrugada"
    assert t["objeto_via_fallback"] is True
    assert t["sujeitos_multiplos"] is False
    assert t["objetos_multiplos"] is False


def test_objetos_de_regencia_medida(nlp):
    casos_regidos = (
        ("Investimos em infraestrutura.", "investir", "infraestrutura"),
        ("Lutamos pela democracia.", "lutar", "democracia"),
    )
    for frase, verbo, objeto in casos_regidos:
        tripla = _uma(frase, nlp)
        assert tripla["verbo"] == verbo
        assert tripla["objeto_no"] == objeto
        assert tripla["objeto_regido"] is True
        assert tripla["objeto_via_fallback"] is False

    casos_fallback = (
        ("Chegamos ao Recife.", "recife"),
        ("Trabalhamos com seriedade.", "seriedade"),
    )
    for frase, objeto in casos_fallback:
        tripla = _uma(frase, nlp)
        assert tripla["objeto_no"] == objeto
        assert tripla["objeto_regido"] is False
        assert tripla["objeto_via_fallback"] is True


def test_classificacao_de_nos_temporais(nlp):
    for no in ("dia", "semana", "2025"):
        assert su.no_temporal(no) is True
    for no in ("dia das mães", "tempo", "148", "governo 2025"):
        assert su.no_temporal(no) is False

    tripla = _uma("O governo trabalhou durante o dia.", nlp)
    assert tripla["no_temporal_sujeito"] is False
    assert tripla["no_temporal_objeto"] is True


def test_classificacao_de_nos_que_nao_sao_entidade(nlp):
    # quantidade/medida e palavra funcional
    for no in ("24h", "081", "4,5", "12,1", "180", "1", "%", "km", "m²", "34°", "metros", "total",
               "um", "cada", "de o", "aquele"):
        assert su.no_nao_entidade(no) is True, no
    # entidades com dígito ou palavras com leitura plausível de ator/coisa ficam
    for no in ("pe-145", "br-232", "cop28", "enem 2024", "r$", "8ª expogesso", "@danielcoelho23",
               "armazém 18", "7 de setembro", "der", "ceo", "opa", "todo", "você", "obra",
               "persona:raquellyra"):
        assert su.no_nao_entidade(no) is False, no

    tripla = _uma("Entregamos mais de 920 km de rodovias.", nlp)
    assert tripla["objeto_no"] == "km"
    assert tripla["no_nao_entidade_objeto"] is True
    assert tripla["no_nao_entidade_sujeito"] is False


def test_persona_por_governador_e_aliases():
    governadores = (
        "Carlos Brandão", "Elmano de Freitas", "Fábio Mitidieri", "Fátima Bezerra",
        "Jerônimo Rodrigues", "João Azevêdo Lins", "Paulo Dantas", "Rafael Fonteles",
        "Raquel Lyra",
    )
    slugs = [su.slug_governador(nome) for nome in governadores]
    assert slugs == [
        "carlosbrandao", "elmanodefreitas", "fabiomitidieri", "fatimabezerra",
        "jeronimorodrigues", "joaoazevedolins", "paulodantas", "rafaelfonteles",
        "raquellyra",
    ]
    assert len(set(slugs)) == 9

    aliases_raquel = ("Raquel Lyra", "Raquel")
    aliases_rafael = ("Rafael Fonteles", "Rafael")
    for no, sintagma in (("eu", "eu"), ("nós", "nós"), ("gente", "a gente"),
                         ("raquel lyra", "Raquel Lyra"), ("raquel", "Raquel")):
        assert su.no_da_rede(no, sintagma, "Raquel Lyra", aliases_raquel) == "persona:raquellyra"
    for no, sintagma in (("eu", "eu"), ("nós", "nós"), ("gente", "a gente"),
                         ("rafael fonteles", "Rafael Fonteles"), ("rafael", "Rafael")):
        assert su.no_da_rede(no, sintagma, "Rafael Fonteles", aliases_rafael) == "persona:rafaelfonteles"

    # A coluna de rede normaliza o pronome objeto; o nó cru permanece em quem chama.
    assert su.no_da_rede("me", "me", "Raquel Lyra", aliases_raquel) == "persona:raquellyra"
    for no, sintagma in (("muita gente", "muita gente"), ("governo", "meu governo"),
                         ("ela", "ela")):
        assert su.no_da_rede(no, sintagma, "Raquel Lyra", aliases_raquel) == no
    assert su.no_da_rede("rafael fonteles", "Rafael Fonteles", "Raquel Lyra", aliases_raquel) == "rafael fonteles"
    assert su.no_da_rede("eu", "eu", None, aliases_raquel) == "eu"


def test_passiva_com_agente_inverte(nlp):
    t = _uma("Os impostos foram aumentados pelo governo.", nlp)
    assert t["voz_passiva"] is True
    assert t["sujeito_no"] == "governo"
    assert t["objeto_no"] == "imposto"


def test_passiva_sem_agente(nlp):
    t = _uma("A escola foi entregue.", nlp)
    assert t["voz_passiva"] is True
    assert t["sujeito"] == ""
    assert t["sujeito_no"] == su.AGENTE_IMPLICITO
    assert t["objeto_no"] == "escola"


def test_passiva_nao_toma_locativo_ou_meio_como_agente(nlp):
    exemplos = (
        ("Investimentos espalhados por todo o Estado.", "espalhar"),
        ("Câmeras espalhadas por toda a Região Metropolitana.", "espalhar"),
        ("Cirurgias realizadas por meio do programa.", "realizar"),
    )
    for frase, verbo in exemplos:
        triplas = su.extrair_svos_pt(frase, nlp)
        t = next(t for t in triplas if t["verbo"] == verbo)
        assert t["voz_passiva"] is True
        assert t["sujeito_no"] == su.AGENTE_IMPLICITO
        assert t["objeto_no"]


def test_passiva_mantem_agente_coletivo_com_toda(nlp):
    triplas = su.extrair_svos_pt("A obra foi realizada por toda a equipe.", nlp)
    t = next(t for t in triplas if t["verbo"] == "realizar")
    assert (t["sujeito_no"], t["objeto_no"]) == ("equipe", "obra")


def test_participio_nomeados_se_refere_a_agentes_nao_a_forcas(nlp):
    frase = "Serão 7 mil novos agentes das nossas forças operativas nomeados pelo nosso governo."
    triplas = su.extrair_svos_pt(frase, nlp)
    t = next(t for t in triplas if t["verbo"] == "nomear")
    assert (t["sujeito_no"], t["objeto_no"]) == ("governo", "agente")


def test_passiva_com_se_separado(nlp):
    tripla = _uma("O futuro se constrói com trabalho.", nlp)
    assert tripla["voz_passiva"] is True
    assert tripla["sujeito_no"] == su.AGENTE_IMPLICITO
    assert tripla["verbo"] == "construir"
    assert tripla["objeto_no"] == "futuro"
    assert "se" not in tripla["objeto"].split()

    reflexiva = _uma("Ele se dedicou ao trabalho.", nlp)
    assert reflexiva["voz_passiva"] is False
    assert reflexiva["sujeito_no"] == "ele"
    assert reflexiva["objeto_no"] != "se"


def test_negacao(nlp):
    t = _uma("Os moradores não aceitaram a proposta.", nlp)
    assert t["negacao"] is True
    assert t["verbo"] == "aceitar"
    assert t["verbo_negado"] == "nao-aceitar"


def test_nao_so_mas_tambem_nao_e_negacao(nlp):
    frases = (
        "Realizamos intervenções que mudam não só a qualidade de vida, mas também a perspectiva de futuro.",
        "O governo não só mudou a política, mas também ampliou o programa.",
    )
    for frase in frases:
        triplas = su.extrair_svos_pt(frase, nlp)
        mudar = [t for t in triplas if t["verbo"] == "mudar"]
        assert mudar
        assert all(t["verbo_negado"] == "mudar" and t["negacao"] is False for t in mudar)


def test_vocativos_nao_sao_sujeitos(nlp):
    casos_ocultos = (
        "Minha gente, assinamos a ordem de serviço.",
        "Pessoal, inauguramos a nova escola.",
    )
    for frase in casos_ocultos:
        tripla = _uma(frase, nlp)
        assert tripla["sujeito_oculto"] is True
        assert tripla["sujeito_no"] == "nós"

    casos_preservados = (
        ("A gente garantiu o atendimento.", "gente", "a gente"),
        ("Meu governo entregou as obras.", "governo", "meu governo"),
        ("Nós, pernambucanos, vamos construir um futuro melhor.", "nós", "nós pernambucanos"),
    )
    for frase, esperado, sintagma in casos_preservados:
        tripla = _uma(frase, nlp)
        assert tripla["sujeito_oculto"] is False
        assert tripla["sujeito_no"] == esperado
        assert tripla["sujeito"] == sintagma


def test_ner_preservada(nlp):
    t = _uma("Raquel Lyra visitou o Recife.", nlp)
    assert t["sujeito_no"] == "raquel lyra"
    assert t["ner_sujeito"] == "raquel lyra"
    assert t["objeto_no"] == "recife"


def test_mention_como_ator(nlp):
    t = _uma("O @governope entregou 200 casas.", nlp)
    # Se o tokenizer separar o '@', o nucleo e 'governope'; ambos aceitos.
    assert t["sujeito_no"] in ("@governope", "governope")
    assert t["objeto_no"] == "casa"


def test_oracao_relativa_sem_fragmento_orfao(nlp):
    # Regressao: expandir_frase_nominal so excluia o pai imediato de uma
    # oracao subordinada, entao netos da oracao (ex: os determinantes do
    # objeto de "previa") sobravam como fragmentos orfaos no sintagma.
    texto = "Os impostos que o pacote previa foram aumentados pelo governo que anunciou o plano."
    triplas = su.extrair_svos_pt(texto, nlp)
    t = next(t for t in triplas if t["verbo_negado"] == "aumentar")
    assert t["sujeito"] == "pelo governo"
    assert t["objeto"] == "os impostos"


def test_oracao_relativa_preserva_nucleo(nlp):
    # Regressao: quando o proprio head do token expandido e uma oracao
    # subordinada (acl:relcl/advcl), o nucleo se auto-excluia da propria
    # expansao, sobrando so os determinantes (ex: "filhos" sumia do objeto).
    texto = "Essas mães que todos os dias se dedicam aos nossos filhos e filhas pernambucanas merecem reconhecimento."
    triplas = su.extrair_svos_pt(texto, nlp)
    t = next(t for t in triplas if t["verbo_negado"] == "dedicar")
    assert "filhos" in t["objeto"]
    assert t["objeto_no"] == "filho"


def test_pronome_relativo_resolve_no_sujeito(nlp):
    # 'que' como nsubj de uma acl:relcl resolve para o antecedente, em vez de virar
    # o proprio sujeito_no.
    texto = "O governo que anunciou o plano foi reeleito."
    triplas = su.extrair_svos_pt(texto, nlp)
    t = next(t for t in triplas if t["verbo_negado"] == "anunciar")
    assert t["sujeito_no"] == "governo"


def test_pronome_relativo_resolvido_reflete_no_sintagma_de_auditoria(nlp):
    # `sujeito` (sintagma de auditoria) e `ner_sujeito` tambem vem do antecedente,
    # nao do token 'que'.
    triplas = su.extrair_svos_pt("O governo que anunciou o plano foi reeleito.", nlp)
    t = next(t for t in triplas if t["verbo_negado"] == "anunciar")
    assert t["sujeito_no"] == "governo"
    assert t["sujeito"] == "o governo"
    triplas = su.extrair_svos_pt("Raquel Lyra, que visitou Caruaru, anunciou obras.", nlp)
    t = next(t for t in triplas if t["verbo_negado"] == "visitar")
    assert t["sujeito_no"] == "raquel lyra"
    assert t["ner_sujeito"] == "raquel lyra"


def test_pronome_relativo_resolve_no_objeto(nlp):
    texto = "O pacote previa os impostos que o governo aumentou."
    triplas = su.extrair_svos_pt(texto, nlp)
    t = next(t for t in triplas if t["verbo_negado"] == "aumentar")
    assert t["objeto_no"] == "imposto"


def test_pronome_relativo_nao_resolve_para_verbo(nlp):
    # Sem guarda de POS, 'que' podia resolver para um VERBO (ex: 'advcl' aponta
    # para o verbo principal). "que" deve permanecer nao-resolvido.
    texto = ("Costuramos um consenso sobre a situação dos prédios-caixão "
             "localizados na Região Metropolitana, que há anos viraram "
             "um problema no Recife, em Olinda e em Jaboatão dos Guararapes.")
    triplas = su.extrair_svos_pt(texto, nlp)
    assert len(triplas) >= 1, f"nenhuma tripla em: {texto!r}"
    for t in triplas:
        assert t["sujeito_no"] != "virar"
        assert t["objeto_no"] != "virar"


def test_sujeito_coordenado_gera_duas_triplas(nlp):
    # Um segundo sujeito coordenado (dep_='conj') fica preso ao primeiro, nao
    # ao verbo, e nao pode sumir da extracao.
    triplas = su.extrair_svos_pt("O governo e a prefeitura lançaram o programa.", nlp)
    sujeitos_no = {t["sujeito_no"] for t in triplas}
    assert sujeitos_no == {"governo", "prefeitura"}
    for t in triplas:
        assert t["objeto_no"] == "programa"
    gov = next(t for t in triplas if t["sujeito_no"] == "governo")
    pref = next(t for t in triplas if t["sujeito_no"] == "prefeitura")
    assert gov["sujeito"] == "o governo"
    assert pref["sujeito"] == "a prefeitura"


def test_objeto_coordenado_gera_duas_triplas(nlp):
    triplas = su.extrair_svos_pt("Raquel Lyra entregou as casas e as estradas.", nlp)
    objetos_no = {t["objeto_no"] for t in triplas}
    assert objetos_no == {"casa", "estrada"}
    for t in triplas:
        assert t["sujeito_no"] == "raquel lyra"


def test_coordenacao_de_adjetivo_nao_trunca_sintagma(nlp):
    # _sob_coordenacao_irma so corta coordenacao de irmao de `token`: coordenacoes
    # aninhadas no sintagma ('governo eficiente e transparente') ficam inteiras.
    t = _uma("O governo eficiente e transparente entregou o programa.", nlp)
    assert t["sujeito"] == "o governo eficiente e transparente"
    assert t["sujeito_no"] == "governo"


def test_no_generico_sinaliza_quem_relativa_livre(nlp):
    # "quem" em relativa livre nao tem antecedente nominal: junta grupos distintos
    # no mesmo no.
    triplas = su.extrair_svos_pt("Quem mora no interior recebe mais atenção.", nlp)
    t = next(t for t in triplas if t["verbo_negado"] == "morar")
    assert t["sujeito_no"] == "quem"
    assert t["no_generico_sujeito"] is True


def test_no_generico_sinaliza_simbora(nlp):
    # "simbora" (interjeicao hortativa) anexada como sujeito por erro do
    # parser -- 21/21 sentencas distintas inspecionadas, 0 leituras
    # alternativas.
    triplas = su.extrair_svos_pt("Simbora garantir cidadania.", nlp)
    t = next(t for t in triplas if t["verbo_negado"] == "garantir")
    assert t["sujeito_no"] == "simbora"
    assert t["no_generico_sujeito"] is True


def test_no_generico_sinaliza_pronome_o_em_clivagem(nlp):
    # "o" como sujeito LITERAL na clivagem "o que X e Y": nao passa por
    # _resolver_pronome_relativo, a lista fechada cobre o caso.
    triplas = su.extrair_svos_pt("O que importa é ver a água chegando.", nlp)
    t = next(t for t in triplas if t["verbo_negado"] == "ver")
    assert t["sujeito_no"] == "o"
    assert t["no_generico_sujeito"] is True


def test_no_generico_sinaliza_isso_anaforico(nlp):
    # Aqui "isso" e o antecedente para o qual "que" resolve; a lista fechada
    # cobre os dois mecanismos.
    triplas = su.extrair_svos_pt("Foi sobre isso que falamos hoje na reunião.", nlp)
    t = next(t for t in triplas if t["verbo_negado"] == "falar")
    assert t["sujeito_no"] == "isso"
    assert t["no_generico_sujeito"] is True


def test_no_generico_nao_sinaliza_ator_real(nlp):
    # Regressao negativa: nao pode super-generalizar e apagar atores reais.
    triplas = su.extrair_svos_pt("A governadora garantiu cidadania.", nlp)
    t = next(t for t in triplas if t["verbo_negado"] == "garantir")
    assert t["no_generico_sujeito"] is False
    assert t["no_generico_objeto"] is False


def test_no_generico_nao_sinaliza_a_gente(nlp):
    # "a gente" (com artigo) e pronome coloquial legitimo para "nos": fica
    # fora da lista fechada de proposito.
    triplas = su.extrair_svos_pt("A gente garantiu segurança.", nlp)
    t = next(t for t in triplas if t["verbo_negado"] == "garantir")
    assert t["sujeito_no"] == "gente"
    assert t["no_generico_sujeito"] is False


def test_verbo_com_maiuscula_inicial_e_lematizado(nlp):
    # Com maiuscula inicial o modelo erra: 'Participei' sai com lema 'participei' e
    # 'Costuramos' vira PROPN. So em minuscula acerta.
    doc = su.analisar("Participei da abertura do evento.", nlp)
    assert next(t for t in doc if t.text.lower() == "participei").lemma_ == "participar"
    doc = su.analisar("Costuramos um consenso sobre a situação.", nlp)
    assert next(t for t in doc if t.text.lower() == "costuramos").pos_ == "VERB"


def test_maiuscula_inicial_preserva_nomes_proprios(nlp):
    # nome proprio (inclusive nome de programa que e verbo, 'Morar Bem') nao vira
    # minuscula; outras sentencas nao sao afetadas.
    doc = su.analisar("Morar Bem é o programa do estado. Assinei o convênio. Raquel Lyra visitou o Recife.", nlp)
    assert doc.text == "Morar Bem é o programa do estado. assinei o convênio. Raquel Lyra visitou o Recife."
    assert "raquel lyra" in {e.text.lower() for e in doc.ents}


def test_maiuscula_inicial_ignora_caixa_alta_e_caractere_que_muda_de_tamanho(nlp):
    # nada muda e os indices nao se deslocam.
    assert su.analisar("ASSINAMOS O CONVÊNIO HOJE.", nlp).text == "ASSINAMOS O CONVÊNIO HOJE."
    assert su.analisar("İstanbul recebeu a comitiva.", nlp).text == "İstanbul recebeu a comitiva."


def test_correcao_de_lemas(nlp):
    # Lemas que continuam errados mesmo em minuscula
    # ('Firmamos convênio...' -> 'firmamos'; 'fico na torcida' -> 'ficor').
    for frase, forma, lema in (("Firmamos convênio com a prefeitura.", "firmamos", "firmar"),
                               ("Eu fico na torcida.", "fico", "ficar")):
        doc = su.analisar(frase, nlp)
        tok = next(t for t in doc if t.text.lower() == forma)
        assert su.lema_verbo(tok) == lema, frase
    assert su.CORRECOES_LEMA["recebi"] == "receber"


def test_sujeito_oculto_primeira_pessoa(nlp):
    t = _uma("Assinei o convênio hoje.", nlp)
    assert (t["sujeito_no"], t["verbo"], t["objeto_no"]) == ("eu", "assinar", "convênio")
    assert t["sujeito"] == "" and t["ner_sujeito"] == ""
    assert t["sujeito_oculto"] is True and t["sujeito_herdado"] is False
    t = _uma("Firmamos convênio com a prefeitura.", nlp)
    assert (t["sujeito_no"], t["verbo"]) == ("nós", "firmar")


def test_sujeito_oculto_pelo_auxiliar(nlp):
    # 'Vamos garantir': a pessoa esta no auxiliar finito, nao no infinitivo.
    t = _uma("Vamos garantir segurança.", nlp)
    assert (t["sujeito_no"], t["verbo"], t["objeto_no"]) == ("nós", "garantir", "segurança")


def test_sujeito_oculto_nao_infere_terceira_pessoa(nlp):
    assert su.extrair_svos_pt("Anunciou investimentos no Sertão.", nlp) == []


def test_sujeito_explicito_nao_e_oculto(nlp):
    t = _uma("O governo assinou o convênio.", nlp)
    assert t["sujeito_no"] == "governo" and t["sujeito_oculto"] is False


def test_sentenca_da_tripla_mantem_texto_original(nlp):
    # A analise usa 'assinamos' (minuscula, Task 5), mas a coluna `sentenca`
    # mostra o texto original do post.
    t = _uma("Assinamos o convênio com a prefeitura.", nlp)
    assert t["sentenca"] == "Assinamos o convênio com a prefeitura."


def test_verbo_coordenado_herda_sujeito(nlp):
    triplas = su.extrair_svos_pt("O governo entregou a escola e inaugurou o hospital.", nlp)
    t = next(t for t in triplas if t["verbo"] == "inaugurar")
    assert (t["sujeito_no"], t["objeto_no"]) == ("governo", "hospital")
    assert t["sujeito_herdado"] is True and t["sujeito_oculto"] is False


def test_verbo_coordenado_com_pessoa_propria_usa_sujeito_oculto(nlp):
    triplas = su.extrair_svos_pt("Entregamos a escola e inauguramos o hospital.", nlp)
    assert {(t["sujeito_no"], t["verbo"]) for t in triplas} == {("nós", "entregar"), ("nós", "inaugurar")}
    assert all(t["sujeito_oculto"] and not t["sujeito_herdado"] for t in triplas)


def test_passiva_coordenada_nao_herda_paciente_como_agente(nlp):
    # 'inaugurada' nao pode virar 'escola -> inaugurar -> ...'.
    triplas = su.extrair_svos_pt("A escola foi entregue e inaugurada.", nlp)
    assert all(t["sujeito_no"] != "escola" for t in triplas)


def test_cadeia_de_coordenacao_termina(nlp):
    # 'entregou' e conj de 'comprou', que e conj de 'planejou' (cadeia de 3 niveis
    # no parser); cada verbo tem objeto proprio.
    texto = "O governo planejou a obra, contratou a empresa, comprou os equipamentos e entregou a escola."
    triplas = su.extrair_svos_pt(texto, nlp)
    assert {(t["sujeito_no"], t["verbo"], t["objeto_no"]) for t in triplas} == {
        ("governo", "planejar", "obra"), ("governo", "contratar", "empresa"),
        ("governo", "comprar", "equipamento"), ("governo", "entregar", "escola")}


def test_participio_reduzido_com_agente(nlp):
    # particípio em oração reduzida: acl + obl:agent sem aux:pass gera tripla
    # quando o agente é explícito.
    t = _uma("Foram 200 ônibus entregues pelo governo do estado.", nlp)
    assert (t["sujeito_no"], t["verbo"], t["objeto_no"]) == ("governo", "entregar", "ônibus")
    assert t["voz_passiva"] is True


def test_participio_reduzido_ancorado_em_numero(nlp):
    # O particípio pende do numero ('39,5'); o paciente e o que ele quantifica.
    t = _uma("São R$ 39,5 milhões investidos pelo nosso governo.", nlp)
    assert (t["sujeito_no"], t["verbo"], t["objeto_no"]) == ("governo", "investir", "r$")


def test_participio_reduzido_sem_agente_nao_gera_tripla(nlp):
    triplas = su.extrair_svos_pt("As obras concluídas em maio beneficiam o bairro.", nlp)
    assert all(t["verbo"] != "concluir" for t in triplas)


def test_xcomp_herda_sujeito_do_regente(nlp):
    t = next(t for t in su.extrair_svos_pt("O governo decidiu investir R$ 10 milhões.", nlp)
             if t["verbo"] == "investir")
    assert (t["sujeito_no"], t["objeto_no"]) == ("governo", "r$")
    assert t["sujeito_herdado"] is True
    t = next(t for t in su.extrair_svos_pt("Você pode cuidar da gente.", nlp) if t["verbo"] == "cuidar")
    assert (t["sujeito_no"], t["objeto_no"]) == ("você", "gente")


def test_xcomp_controlado_pelo_objeto(nlp):
    # 'convenceram a menina a postar': o sujeito de 'postar' e 'menina'
    # (nsubj:xsubj nas dependencias enhanced; Caseli; Nunes, 2023, cap. 6.6).
    triplas = su.extrair_svos_pt("As colegas convenceram a menina a postar a foto.", nlp)
    t = next(t for t in triplas if t["verbo"] == "postar")
    assert (t["sujeito_no"], t["objeto_no"]) == ("menina", "foto")


def test_coordenado_de_xcomp_herda_em_cadeia(nlp):
    triplas = su.extrair_svos_pt("Eles ajudaram a construir e a defender Pernambuco.", nlp)
    t = next(t for t in triplas if t["verbo"] == "defender")
    assert (t["sujeito_no"], t["objeto_no"]) == ("eles", "pernambuco")


def test_cadeia_de_xcomp_herda_do_primeiro_regente(nlp):
    # quer -> continuar -> ajudar -> construir (3 niveis de xcomp).
    triplas = su.extrair_svos_pt("O governo quer continuar a ajudar a construir casas.", nlp)
    t = next(t for t in triplas if t["verbo"] == "construir")
    assert (t["sujeito_no"], t["objeto_no"]) == ("governo", "casa")


def test_modal_mais_passiva_resolve_no_participio(nlp):
    # cadeias verbo-modal + particípio: nao pode sair
    # '[agente implicito] -> dever -> obra'.
    triplas = su.extrair_svos_pt("A obra deve ser entregue pelo governo em maio.", nlp)
    assert {(t["sujeito_no"], t["verbo"], t["objeto_no"]) for t in triplas} == {("governo", "entregar", "obra")}


def test_maiuscula_inicial_nao_quebra_nome_com_preposicao(nlp):
    # 'Vale' nao pode virar VERB na 2a passagem e sumir com a tripla.
    triplas = su.extrair_svos_pt("Vale do São Francisco recebe investimentos do estado.", nlp)
    assert ("vale do são francisco", "receber", "investimento") in {
        (t["sujeito_no"], t["verbo"], t["objeto_no"]) for t in triplas}


def test_maiuscula_inicial_so_apos_pontuacao(nlp):
    # corte de sentenca errado na 1a passagem ('Conheci dona | Nega') nao pode
    # fazer o nome 'Nega' virar o verbo 'negar'.
    doc = su.analisar("Mudança de verdade. Conheci dona Nega ainda durante a campanha.", nlp)
    assert "Nega" in doc.text
    triplas = su.extrair_svos_pt("Mudança de verdade. Conheci dona Nega ainda durante a campanha.", nlp)
    assert all(t["verbo"] != "negar" for t in triplas)


def test_xcomp_controle_pelo_objeto_so_em_verbos_de_controle(nlp):
    # nem todo obj do regente controla o infinitivo.
    triplas = su.extrair_svos_pt("Não tem preço ver a alegria dos nossos estudantes.", nlp)
    assert all(t["sujeito_no"] != "preço" for t in triplas)
    triplas = su.extrair_svos_pt("Garantir comida na mesa da nossa gente vai mudar Pernambuco.", nlp)
    assert all(t["sujeito_no"] != "comida" for t in triplas)


def test_sujeito_herdado_carrega_flag_de_duplicidade(nlp):
    # 'estuda' tem dois nsubj por erro do parser; 'faz' herda os dois e precisa
    # da flag para cair no filtro da rede.
    triplas = su.extrair_svos_pt(
        "É por isso que o nosso compromisso é com quem estuda, pesquisa e faz ciência com dedicação.", nlp)
    herdadas = [t for t in triplas if t["verbo"] == "fazer"]
    assert herdadas and all(t["sujeito_herdado"] and t["sujeitos_multiplos"] for t in herdadas)


def test_cadeia_longa_de_xcomp_nao_perde_o_sujeito(nlp):
    # o limite de profundidade nao pode cortar cadeias reais.
    triplas = su.extrair_svos_pt("O governo quer continuar a tentar ajudar a querer começar a construir casas.", nlp)
    t = next(t for t in triplas if t["verbo"] == "construir")
    assert (t["sujeito_no"], t["objeto_no"]) == ("governo", "casa")


def test_participio_coordenado_a_passiva_herda_o_paciente(nlp):
    # o 2o participio nao tem nsubj:pass proprio.
    triplas = {(t["sujeito_no"], t["verbo"], t["objeto_no"]) for t in
               su.extrair_svos_pt("A obra deve ser entregue pelo governo e fiscalizada pela prefeitura.", nlp)}
    assert triplas == {("governo", "entregar", "obra"), ("prefeitura", "fiscalizar", "obra")}
    triplas = {(t["sujeito_no"], t["verbo"], t["objeto_no"]) for t in
               su.extrair_svos_pt("A escola foi entregue e inaugurada pela prefeitura.", nlp)}
    assert ("prefeitura", "inaugurar", "escola") in triplas


def test_lema_pela_forma_quando_o_modelo_erra(nlp):
    # 1a pessoa com lema quebrado; o infinitivo vem da terminacao da forma, aceito
    # so se um unico candidato existe no vocabulario.
    for frase, forma, lema in (("Chamei a equipe.", "chamei", "chamar"),
                               ("Conheci dona Maria.", "conheci", "conhecer"),
                               ("Cheguei ao Recife.", "cheguei", "chegar"),
                               ("Fiquei feliz com a obra.", "fiquei", "ficar"),
                               ("Celebro a vitória.", "celebro", "celebrar"),
                               ("Comecei o dia cedo.", "comecei", "começar")):
        doc = su.analisar(frase, nlp)
        tok = next(t for t in doc if t.text.lower() == forma)
        assert su.lema_verbo(tok) == lema, frase


def test_lema_certo_nao_muda(nlp):
    for frase, forma, lema in (("O governo investiu na obra.", "investiu", "investir"),
                               ("Entregamos a escola.", "entregamos", "entregar"),
                               ("Eles vão ver o resultado.", "ver", "ver")):
        doc = su.analisar(frase, nlp)
        tok = next(t for t in doc if t.text.lower() == forma)
        assert su.lema_verbo(tok) == lema, frase


def test_lemas_irregulares_observados_na_escala(nlp):
    casos = (
        ("Tivemos a oportunidade de conversar.", "tivemos", "ter"),
        ("Trouxemos investimentos para Pernambuco.", "trouxemos", "trazer"),
        ("Demos sequência ao programa.", "demos", "dar"),
        ("É o futuro que sempre sonhou.", "sonhou", "sonhar"),
        ("Eu não perco a oportunidade.", "perco", "perder"),
        ("O governo reconstrói as estradas.", "reconstrói", "reconstruir"),
    )
    for frase, forma, esperado in casos:
        doc = su.analisar(frase, nlp)
        token = next(t for t in doc if t.text.lower() == forma)
        assert su.lema_verbo(token) == esperado, (frase, token.lemma_)


def test_no_nominal_remove_pontuacao_final_sem_perder_sintagma(nlp):
    assert su.limpar_pontuacao_no("vídeos!") == "vídeos"
    assert su.limpar_pontuacao_no("R$ 23 milhões") == "R$ 23 milhões"


def test_lemas_de_formas_flexionadas(nlp):
    casos = (
        ("Com eles, construímos uma relação de confiança.", "construímos", "construir"),
        ("Parabéns a cada trabalhador que constrói essa história.", "constrói", "construir"),
        ("Investimos na reforma, que abrangeu o refeitório.", "abrangeu", "abranger"),
        ("Amanhã, sigo para Brasília.", "sigo", "seguir"),
        ("Trabalharemos sempre pela paz.", "trabalharemos", "trabalhar"),
        ("Agradeço a todos pela confiança.", "agradeço", "agradecer"),
        ("Que não esqueçamos o real significado deste feriado.", "esqueçamos", "esquecer"),
        ("Não abrirei mão da responsabilidade fiscal.", "abrirei", "abrir"),
        ("Daqui de Dubai, dou meus parabéns ao presidente.", "dou", "dar"),
        ("Levo para minha vida os ensinamentos que recebi.", "levo", "levar"),
        ("Não perdi a oportunidade de testar o ringue.", "perdi", "perder"),
        ("Precisamos colocá-lo em prática.", "colocá-lo", "colocar"),
        ("Os prefeitos vão reunir-se amanhã.", "reunir-se", "reunir"),
    )
    for frase, forma, esperado in casos:
        doc = su.analisar(frase, nlp)
        token = next(t for t in doc if t.text.lower() == forma)
        assert su.lema_verbo(token) == esperado, (frase, token.lemma_)


def test_lema_de_irregulares_e_pra(nlp):
    # irregulares que a terminacao nao resolve vao para CORRECOES_LEMA;
    # 'pra' (preposicao marcada VERB) nao vira 'prar'.
    for chave, lema in (("tive", "ter"), ("fizemos", "fazer"), ("viemos", "vir"), ("sintar", "sentir"),
                        ("confira", "conferir"), ("protejir", "proteger"), ("possamos", "poder"),
                        ("fujor", "fugir"), ("repito", "repetir"), ("façam", "fazer")):
        assert su.CORRECOES_LEMA[chave] == lema, chave
    assert su._lema_pela_forma("pra", nlp.vocab) is None


def test_impessoal_sem_tripla(nlp):
    assert su.extrair_svos_pt("Choveu muito ontem.", nlp) == []


def test_entrada_vazia(nlp):
    assert su.extrair_svos_pt("", nlp) == []
    assert su.extrair_svos_pt(None, nlp) == []
    assert su.extrair_svos_pt("   \n  ", nlp) == []


def test_resolver_ultima_saida(tmp_path):
    assert su.resolver_ultima_saida(tmp_path / "nao_existe", "x.csv") is None
    assert su.resolver_ultima_saida(tmp_path, "x.csv") is None

    a = tmp_path / "a_20240101"; a.mkdir(); (a / "x.csv").write_text("1")
    b = tmp_path / "b_20240102"; b.mkdir(); (b / "x.csv").write_text("2")
    c = tmp_path / "c_sem_arquivo"; c.mkdir()
    os.utime(a / "x.csv", (1_700_000_000, 1_700_000_000))
    os.utime(b / "x.csv", (1_700_000_100, 1_700_000_100))

    assert su.resolver_ultima_saida(tmp_path, "x.csv") == b   # mais recente pelo mtime, nao pelo nome


@pytest.mark.parametrize("forma, lema", [
    ("trata-se", "tratar"), ("tornou-se", "tornar"), ("inscreva-se", "inscrever"),
    ("tornando-se", "tornar"), ("tê-la", "ter"), ("desejo-lhe", "desejar"),
    ("desejo-lhes", "desejar"), ("recebê-lo", "receber"), ("lembrem-se", "lembrar"),
    ("vê-la", "ver"), ("destacaram-se", "destacar"), ("sinto-me", "sentir"),
    ("expandi-lo", "expandir"), ("cuidar-se", "cuidar"), ("leia-se", "ler"),
    ("entregaram-se", "entregar"), ("inspirando-nos", "inspirar"), ("plantou-se", "plantar"),
    ("amá-las", "amar"), ("homenageá-lo", "homenagear"),
])
def test_lema_da_enclise_reconstroi_o_infinitivo(nlp, forma, lema):
    assert su.lema_da_enclise(forma, nlp.vocab) == lema


@pytest.mark.parametrize("forma", [
    "guarda-chuva", "bem-vindo", "covid-19", "sexta-feira", "ex-governador",
    "vice-governadora", "bem-estar", "bate-papo", "governo", "divirta-se",
])
def test_lema_da_enclise_nao_decide_fora_do_recorte(nlp, forma):
    assert su.lema_da_enclise(forma, nlp.vocab) is None


def test_lema_verbo_usa_a_enclise_com_maiuscula_inicial(nlp):
    for frase, lema in (("Inscreva-se no programa.", "inscrever"),
                        ("Destacaram-se as escolas do interior.", "destacar")):
        token = next(t for t in nlp(frase) if "-" in t.text)
        assert su.lema_verbo(token) == lema


@pytest.mark.parametrize("no, esperado", [
    ("presidente lula", "lula"),
    ("governadora regina sousa", "regina sousa"),
    ("dr. hélio", "hélio"),
    ("dr cláudio castro", "cláudio castro"),
    ("sr. euler martins", "euler martins"),
    ("coronel josé dias", "josé dias"),
    ("ministro @ruicostaoficial", "@ruicostaoficial"),
    # cargo/órgão, título sozinho e palavra que só começa igual: não mudam
    ("ministro da pesca", "ministro da pesca"),
    ("presidente dos correios", "presidente dos correios"),
    ("secretaria de esportes", "secretaria de esportes"),
    ("presidente", "presidente"),
    ("major", "major"),
    ("governo", "governo"),
    ("gov e o inovação aberta para", "gov e o inovação aberta para"),
])
def test_sem_titulo_de_cargo(no, esperado):
    assert su.sem_titulo_de_cargo(no) == esperado


def test_no_da_rede_tira_titulo_e_reconhece_governador_pelo_cargo():
    aliases = ("Raquel Lyra", "Raquel")
    assert su.no_da_rede("governadora raquel lyra", "a governadora raquel lyra",
                         "Raquel Lyra", aliases) == "persona:raquellyra"
    assert su.no_da_rede("presidente lula", "o presidente lula", "Raquel Lyra", aliases) == "lula"
    assert su.no_da_rede("ministro da pesca", "o ministro da pesca", "Raquel Lyra", aliases) == "ministro da pesca"
    # sem governador a função não normaliza nada (comportamento anterior)
    assert su.no_da_rede("presidente lula", "o presidente lula", None, aliases) == "presidente lula"


# Formas verbais que o modelo não lematiza.
@pytest.mark.parametrize("forma, lema", [
    ("fiz", "fazer"),
    ("faremos", "fazer"),
    ("fazermos", "fazer"),
    ("faríamos", "fazer"),
    ("amo", "amar"),
    ("vim", "vir"),
    ("venho", "vir"),
    ("siga", "seguir"),
    ("sigamos", "seguir"),
    ("vivi", "viver"),
    ("vivam", "viver"),
    ("regem", "reger"),
    ("virarmos", "virar"),
    ("gere", "gerar"),
    ("digam", "dizer"),
    ("diga", "dizer"),
    ("saímos", "sair"),
    ("provei", "provar"),
    ("lancei", "lançar"),
    ("tenhamos", "ter"),
    ("trocamos", "trocar"),
    ("vejo", "ver"),
    ("vejam", "ver"),
    ("alcancem", "alcançar"),
    ("perca", "perder"),
    ("aprendi", "aprender"),
    ("aprendam", "aprender"),
    ("cumprirmos", "cumprir"),
    ("restrinja", "restringir"),
    ("realizarmos", "realizar"),
    ("pudermos", "poder"),
    ("levo", "levar"),
    ("levarmos", "levar"),
    ("recebo", "receber"),
    ("ouça", "ouvir"),
    ("corríamos", "correr"),
    ("criarmos", "criar"),
    ("elegi", "eleger"),
    ("homenageio", "homenagear"),
    ("escolhi", "escolher"),
    ("quiserem", "querer"),
    ("influenciarmos", "influenciar"),
])
def test_lemas_de_formas_irregulares(forma, lema):
    assert su.lema_verbo(SimpleNamespace(text=forma)) == lema


@pytest.mark.parametrize("lema_errado, lema", [("atendir", "atender"), ("promovir", "promover"), ("mantir", "manter")])
def test_lemas_quebrados_do_modelo_sao_corrigidos(nlp, lema_errado, lema):
    token = SimpleNamespace(text="atendidos", lemma_=lema_errado, vocab=nlp.vocab)
    assert su.lema_verbo(token) == lema


def test_gerundio_adverbial_herda_o_sujeito_do_verbo_principal(nlp):
    # Em PT o sujeito do gerúndio adverbial é o da oração principal.
    triplas = {(t["sujeito_no"], t["verbo"], t["objeto_no"]): t["sujeito_herdado"]
               for t in su.extrair_svos_pt("O governo entrega obras, beneficiando as famílias.", nlp)}
    assert triplas.get(("governo", "beneficiar", "família")) is True
    assert triplas.get(("governo", "entregar", "obra")) is False


def test_gerundio_coordenado_herda_o_sujeito_oculto_da_principal(nlp):
    texto = ("Estou fisicamente longe da terrinha, participando da COP28, mas assim celebro meu aniversário "
             "de um jeito que muito me orgulha: representando meu Pernambuco no mundo e buscando mais "
             "oportunidades pra nossa gente.")
    triplas = {(t["sujeito_no"], t["verbo"], t["objeto_no"]) for t in su.extrair_svos_pt(texto, nlp)}
    assert ("eu", "representar", "pernambuco") in triplas
    assert ("eu", "buscar", "oportunidade") in triplas


def test_gerundio_que_modifica_substantivo_nao_herda_o_sujeito(nlp):
    triplas = {(t["sujeito_no"], t["verbo"], t["objeto_no"])
               for t in su.extrair_svos_pt("Vi a menina cantando uma música.", nlp)}
    assert ("eu", "cantar", "música") not in triplas


@pytest.mark.parametrize("frase, sujeito, verbo, objeto", [
    ("Assinei o decreto.", "eu", "assinar", "decreto"),
    ("Autorizei as obras do hospital.", "eu", "autorizar", "obra"),
    ("Hoje celebrei o aniversário da cidade.", "eu", "celebrar", "aniversário"),
])
def test_preterito_de_primeira_pessoa_que_o_modelo_marca_como_terceira(nlp, frase, sujeito, verbo, objeto):
    triplas = {(t["sujeito_no"], t["verbo"], t["objeto_no"]): t["sujeito_oculto"]
               for t in su.extrair_svos_pt(frase, nlp)}
    assert triplas.get((sujeito, verbo, objeto)) is True


def test_verbo_coordenado_em_primeira_pessoa_nao_herda_o_sujeito_da_outra_oracao(nlp):
    texto = "Aproveitamos a ocasião e assinei o decreto."
    triplas = {(t["sujeito_no"], t["verbo"], t["objeto_no"]): t["sujeito_herdado"]
               for t in su.extrair_svos_pt(texto, nlp)}
    assert triplas.get(("eu", "assinar", "decreto")) is False
    assert ("nós", "assinar", "decreto") not in triplas


def test_terceira_pessoa_em_ui_ai_nao_vira_primeira(nlp):
    triplas = {(t["sujeito_no"], t["verbo"], t["objeto_no"]) for t in
               su.extrair_svos_pt("O programa inclui novas escolas e o governo constrói casas.", nlp)}
    assert not any(s in ("eu", "nós") for s, _, _ in triplas)


def test_que_relativo_marcado_como_advcl_resolve_para_o_substantivo_anterior(nlp):
    # O parser às vezes liga "obra, que vai fortalecer..." como advcl, não acl:relcl.
    texto = "Ofereceu segurança para a obra, que vai fortalecer toda a região e atrair novos investimentos."
    triplas = {(t["sujeito_no"], t["verbo"], t["objeto_no"]) for t in su.extrair_svos_pt(texto, nlp)}
    assert ("obra", "fortalecer", "região") in triplas
    assert ("obra", "atrair", "investimento") in triplas


def test_que_de_clivagem_com_verbo_em_primeira_pessoa_nao_resolve_para_substantivo(nlp):
    texto = "É assim, com planejamento, trabalho e ação, que vamos mudar Pernambuco de verdade."
    triplas = {(t["sujeito_no"], t["verbo"], t["objeto_no"]) for t in su.extrair_svos_pt(texto, nlp)}
    assert ("ação", "mudar", "pernambuco") not in triplas


@pytest.mark.parametrize("frase, verbo, objeto", [
    ("Temos pressa.", "ter", "pressa"),
    ("A obra faz parte do plano.", "fazer", "parte"),
    ("Demos mais um passo importante.", "dar", "passo"),
    ("Não temos pressa.", "nao-ter", "pressa"),     # negada continua locução
])
def test_locucao_verbal_e_sinalizada(nlp, frase, verbo, objeto):
    triplas = [t for t in su.extrair_svos_pt(frase, nlp) if t["objeto_no"] == objeto]
    assert triplas, frase
    assert triplas[0]["verbo_negado"] == verbo
    assert triplas[0]["locucao_verbal"] is True


def test_verbo_leve_com_objeto_de_verdade_nao_e_locucao(nlp):
    triplas = su.extrair_svos_pt("Fizemos uma escola nova e damos bolsas aos alunos.", nlp)
    assert triplas
    assert not any(t["locucao_verbal"] for t in triplas)


def test_locucao_verbal_aceita_verbo_negado():
    assert su.locucao_verbal("nao-ter", "pressa") is True
    assert su.locucao_verbal("ter", "escola") is False


@pytest.mark.parametrize("frase, verbo, objeto", [
    # frases reais em que o oblíquo caía no fallback
    ("O parque margeia o Rio Ipojuca e conta com espaços de proteção ambiental e com equipamentos de lazer.", "contar", "espaço"),
    ("Quero agradecer demais à Amanda Aires, Paulo Nery e Ellen Viégas, pela dedicação imensa.", "agradecer", "amanda aires"),
    ("A gente sonhou muito com esse momento.", "sonhar", "momento"),
    ("Esse é o resultado de um governo que investe na educação desde a primeira infância.", "investir", "educação"),  # em + o
])
def test_regencia_fixa_promove_obl_a_objeto_regido(nlp, frase, verbo, objeto):
    t = [x for x in su.extrair_svos_pt(frase, nlp) if x["verbo"] == verbo and x["objeto_no"] == objeto]
    assert t, (frase, [(x["verbo"], x["objeto_no"]) for x in su.extrair_svos_pt(frase, nlp)])
    assert t[0]["objeto_regido"] is True
    assert t[0]["objeto_via_fallback"] is False


def test_regencia_nao_rouba_o_obj_de_verbo_transitivo(nlp):
    triplas = su.extrair_svos_pt("Participamos da abertura e contamos com o apoio. Assinamos o convênio com o município.", nlp)
    convenio = [t for t in triplas if t["verbo"] == "assinar"]
    assert convenio and convenio[0]["objeto_no"] == "convênio"
    assert convenio[0]["objeto_regido"] is False


def test_adjunto_com_verbo_de_regencia_diferente_continua_fallback(nlp):
    t = _uma("Trabalhamos com seriedade.", nlp)
    assert t["objeto_via_fallback"] is True and t["objeto_regido"] is False


def test_preposicao_de_adjunto_com_verbo_regido_continua_fallback(nlp):
    t = [x for x in su.extrair_svos_pt("Participamos em Recife.", nlp) if x["verbo"] == "participar"][0]
    assert t["objeto_via_fallback"] is True and t["objeto_regido"] is False


@pytest.mark.parametrize("frase, verbo", [
    ("Foi nesse sentido que participamos hoje do 6º Congresso Pernambucano de Municípios.", "participar"),
    ("Os movimentos sociais vão cuidar da mão de obra.", "cuidar"),
])
def test_pares_reprovados_na_medicao_continuam_fora_das_regencias(nlp, frase, verbo):
    assert all((verbo, p) not in su.REGENCIAS for p in ("de", "em", "com", "a"))


def test_gerundio_nao_herda_sujeito_temporal(nlp):
    texto = "2024 presenteia-nos com uma edição memorável, dando início à temporada de festas."
    triplas = {(t["sujeito_no"], t["verbo"]) for t in su.extrair_svos_pt(texto, nlp)}
    assert ("2024", "dar") not in triplas


def test_gerundio_depois_de_verbo_de_exibicao_herda_o_objeto(nlp):
    triplas = {(t["sujeito_no"], t["verbo"], t["objeto_no"]): t["sujeito_herdado"]
               for t in su.extrair_svos_pt("Vídeo mostra governadora falando sobre a novidade.", nlp)}
    assert ("vídeo", "mostrar", "governadora") in triplas
    assert ("vídeo", "falar", "novidade") not in triplas


def test_subjuntivo_em_lista_com_virgula_herda_o_sujeito_da_subordinada(nlp):
    texto = "Minha gente, o nosso governo trabalha para que Pernambuco cresça, gere empregos e ofereça condições."
    triplas = {(t["sujeito_no"], t["verbo"], t["objeto_no"]) for t in su.extrair_svos_pt(texto, nlp)}
    assert ("pernambuco", "gerar", "emprego") in triplas
    assert ("pernambuco", "oferecer", "condição") in triplas
    assert ("governo", "gerar", "emprego") not in triplas


@pytest.mark.parametrize("frase, forma, esperado", [
    # pretérito e imperfeito do indicativo em -eram/-iram/-iam/-oram nao sao subjuntivo,
    # embora terminem em '-a'/'-am' (verbos -er/-ir).
    ("Os prefeitos receberam os recursos.", "receberam", False),
    ("Eles fizeram a estrada.", "fizeram", False),
    ("Os ônibus partiram cedo.", "partiram", False),
    ("As equipes faziam as obras.", "faziam", False),
    ("As escolas tinham merenda.", "tinham", False),
    # O subjuntivo de verdade continua reconhecido, inclusive quando o modelo marca indicativo ('gere').
    ("O nosso governo trabalha para que Pernambuco cresça, gere empregos e ofereça condições.", "gere", True),
    ("O nosso governo trabalha para que Pernambuco cresça, gere empregos e ofereça condições.", "ofereça", True),
    ("Queremos que eles abram as portas.", "abram", True),
])
def test_parece_subjuntivo_nao_confunde_preterito_e_imperfeito(nlp, frase, forma, esperado):
    token = next(t for t in su.analisar(frase, nlp) if t.lower_ == forma)
    assert su._parece_subjuntivo(token) is esperado


def test_lista_de_indicativo_apos_subordinada_mantem_o_sujeito_principal(nlp):
    texto = "O governo trabalha para que Pernambuco cresça, e entrega obras todos os dias."
    triplas = {(t["sujeito_no"], t["verbo"], t["objeto_no"]) for t in su.extrair_svos_pt(texto, nlp)}
    assert ("governo", "entregar", "obra") in triplas
    assert ("pernambuco", "entregar", "obra") not in triplas


def test_gerundio_separado_por_virgula_do_verbo_de_exibicao_nao_herda_o_objeto(nlp):
    texto = "Hoje é dia de mostrar o antes e depois da estrada, ligando o distrito ao centro."
    triplas = {(t["sujeito_no"], t["verbo"]) for t in su.extrair_svos_pt(texto, nlp)}
    assert ("antes", "ligar") not in triplas


@pytest.mark.parametrize("frase, sujeito", [
    ("O engenheiro Igor Ribeiro assume a pasta.", "igor ribeiro"),
    ("O ministro Renan Filho vistoriou as obras.", "renan filho"),
    ("A empresa EDP irá construir um linhão.", "edp"),
])
def test_cargo_seguido_de_nome_usa_o_nome_como_no(nlp, frase, sujeito):
    triplas = su.extrair_svos_pt(frase, nlp)
    assert triplas and triplas[0]["sujeito_no"] == sujeito
    assert triplas[0]["sujeito"].lower().startswith(("o engenheiro", "o ministro", "a empresa"))  # auditoria preserva o sintagma


def test_cargo_sem_nome_continua_sendo_o_no(nlp):
    triplas = su.extrair_svos_pt("O ministro prestigia Sergipe com sua presença.", nlp)
    assert triplas and triplas[0]["sujeito_no"] == "ministro"


def test_governadora_com_nome_continua_virando_persona_na_rede(nlp):
    triplas = su.extrair_svos_pt("A governadora Raquel Lyra inaugurou a escola.", nlp)
    assert triplas
    assert su.no_da_rede(triplas[0]["sujeito_no"], triplas[0]["sujeito"], "Raquel Lyra", ("Raquel Lyra",)) == "persona:raquellyra"


def test_participio_sem_agente_nao_vira_passiva_por_decisao_de_projeto(nlp):
    """Decisão de projeto: nem todo particípio sem agente é passiva (a regra geral erra mais do que
    acerta), então adjetivos participiais não geram tripla."""
    for frase, lema in [("Muito obrigada pelo carinho de todos.", "obrigar"),
                        ("Água tratada e de qualidade chegando para todas e todos!", "tratar")]:
        assert not any(t["verbo"] == lema and t["sujeito_no"] == "[agente implícito]"
                       for t in su.extrair_svos_pt(frase, nlp)), frase


@pytest.mark.parametrize("frase, objeto", [
    ("Queremos mais escrivães.", "escrivão"),
    ("Entregamos três feirões.", "feirão"),
    ("Fizemos reuniões com os prefeitos.", "reunião"),
])
def test_plural_irregular_em_oes_e_aes_vira_singular_no_no(nlp, frase, objeto):
    triplas = su.extrair_svos_pt(frase, nlp)
    assert triplas and triplas[0]["objeto_no"] == objeto


def test_plural_que_o_modelo_ja_lematiza_nao_muda(nlp):
    triplas = su.extrair_svos_pt("Inauguramos várias ações importantes.", nlp)
    assert triplas and triplas[0]["objeto_no"] == "ação"


def test_locucoes_fazer_anuncio_e_entrega():
    import svo_utils as su
    assert su.locucao_verbal("fazer", "anúncio") and su.locucao_verbal("nao-fazer", "entrega")
