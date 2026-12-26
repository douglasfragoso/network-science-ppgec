# Análise narrativa computacional — Raquel Lyra no Instagram (2023–2025)

Pipeline em Python para extrair **quem faz o quê a quem** de posts de Instagram em português brasileiro, via triplas Sujeito-Verbo-Objeto (SVO) com tratamento explícito de voz passiva, e representar as narrativas como redes dirigidas e ponderadas.

Projeto de pesquisa (UPE). MVP com amostra de 50 posts de Raquel Lyra (PE), extração em dois níveis (SVO por regras e extração com LLM), medida contra um gabarito auditado de 246 relações.

## Pergunta de pesquisa

Em que medida a combinação de um extrator Sujeito-Verbo-Objeto (SVO) baseado em regras e de etapas com LLM (recapturar as relações que o SVO perdeu e julgar automaticamente as triplas) recupera as relações narrativas (quem faz o quê a quem) em posts do Instagram, em comparação com o SVO sozinho?

A voz passiva é convertida para a estrutura Agente-Verbo-Paciente (AVP):

```text
SVO sintático:  a escola → foi entregue → pelo governo
AVP analítico:  governo  → entregar     → escola
```

## Dados

| Governadora | UF | Posts coletados | Após a limpeza | Amostra |
|---|---|---:|---:|---:|
| Raquel Lyra | PE | 2.652 | 2.617 | 50 |

Colunas usadas: `Date`, `Message`, `Post-ID` e métricas de engajamento. Distribuição e cobertura temporal são geradas pelo pré-processamento (`auditoria_*.csv/.png`).

## Pipeline

### SVO + regras

```text
Corpus → Pré-processamento → Extração SVO (spaCy + regras) → Filtros da rede → Rede
```

### Extensão com LLM

O LLM só acrescenta etapas entre a extração SVO e os filtros da rede; as demais são as mesmas.

```text
Corpus → Pré-processamento → Extração SVO → Regras da rede (erros do parser) → Recaptura LLM
       → Ajustes e regras → Juiz LLM → Corretor LLM → Filtros da rede → Rede
```

As regras de erro do parser são aplicadas antes do LLM para escolher onde ele recaptura: as sentenças com verbo sem tripla aproveitada vão à recaptura, e o juiz avalia as triplas aproveitadas do SVO e as corrigidas. As recapturadas entram só com os ajustes e as regras.

| Passo | Notebook ou módulo | Entrada → saída |
|---|---|---|
| Pré-processamento | `01-preprocessing/notebooks/01_preprocessing.ipynb` | `docs/Datasets/*/*.csv` → `corpus_limpo.csv`, `retencao_por_governador.csv` |
| Extração SVO | `02-analise-narrativa/notebooks/01_extracao_svo.ipynb` (`svo_utils.py`) | corpus limpo → `triplets.csv`, `posts.csv`, `narrativas_agregadas.csv`, `validacao_svo.csv` |
| Extração LLM (liga/desliga) | `notebooks/02_extracao_llm.ipynb` (`pipeline_llm.py`, `extracao.py`, `llm_cliente.py`) | `triplets.csv` → `triplets_llm.csv`, `triplas_julgadas.csv`, `correcoes.csv`, `resultado.json`, cache das respostas |
| Rede | `notebooks/03_rede_narrativa.ipynb` (`rede_utils.py`) | triplas → `metricas_nos.csv`, `rede_narrativa.png`, `rede_narrativa_completa.png`, `rede_ego_*.png`, `rede.graphml`, `rede_interativa.html` |
| Avaliação | `notebooks/04_avaliacao.ipynb` (`avaliacao_svo.py`) | triplas × gabarito → resumo, detalhe e causas de erro |

### O que é capturado e o que o filtro faz

As regras da rede são aplicadas em duas etapas, com as mesmas flags nas duas versões:

1. **Erros do parser.** Saem objeto via fallback (oblíquo que virou objeto), verbo com 2+ sujeitos ou objetos (ambíguo), nó genérico não resolvido (`que`, `isso`; `quem` fica) e locução verbal. O que sobra é o que se **avalia** e o que define a fila do LLM. No pipeline só SVO não é um passo à parte: `montar_rede` aplica as mesmas flags; separá-las serve para avaliar a extração antes dos filtros que tiram relações certas.
2. **Filtros da rede: a relação pode estar certa, mas não vira aresta.** Saem passiva sem agente, `quem` sem antecedente, nó temporal, número ou medida e autolaço da persona.

| Etapa | Só SVO | SVO + LLM |
|---|---|---|
| Extraídas | 256 (47 posts) | 234 (os erros do parser saem antes do LLM: 256 → 170 aproveitadas, + recaptura, juiz, corretor e 2ª recaptura) |
| 1. Erros do parser | 256 → 170 (fallback 58, 2+ 12, genérico 9, locução 7) | 234 → 234 |
| = **Avaliadas** | **170** (F1 56,4%) | **234** (F1 92,3%) |
| 2. Filtros da rede | 170 → 146 (passiva sem agente 11, `quem` 4, temporal 7, número 1, autolaço 1) | 234 → 198 (passiva sem agente 23, `quem` 9, temporal 2, número 2) |
| = **Rede** | **146** triplas, 38 posts, 154 nós, 141 pares | **198** triplas, 46 posts, 181 nós, 178 pares |

A avaliação mede a extração antes dos filtros da rede: 24 triplas do SVO (14 corretas) e 36 do SVO + LLM (34 corretas) contam na medida, mas não viram aresta. Tripla repetida **não** é removida: soma peso na aresta, que fica mais grossa. “Verbo com 2+ sujeitos ou objetos” é ambiguidade do parser, não repetição.

A fila da recaptura leva ao LLM só as sentenças com algum verbo sem tripla aproveitada, uma sentença por chamada, com a frase anterior como contexto e a lista dos verbos a recuperar. As triplas que saíram como erro do parser não são julgadas.

### Opções que reduzem as chamadas

Ficam em `extracao_llm`, no `params.yaml`:

| Opção | Padrão | Efeito |
|---|---|---|
| `fila_exige_nome` | `true` | Sentença sem substantivo, nome próprio, pronome ou numeral não vai à recaptura |
| `verbos_fora_da_fila` | ligação, `ir`, `vir`, `acontecer`, `poder`, `dever` | Sentença em que todos os verbos a recuperar estão na lista não vai à recaptura |
| `corretor_ignora_motivos` | locução, bordão, crédito, legenda... | Tripla reprovada por motivo sem conserto não vai ao corretor |
| `juiz_nas_recapturas` | `false` | As triplas das duas recapturas entram sem juiz, marcadas com `juiz_resposta = sem juiz` |

Com o padrão, a amostra pede 489 respostas ao LLM (143 de 272 sentenças na fila). No pareamento automático, saem 245 triplas, com precisão de 87,3, recall de 87,0 e F1 de 87,2; a rodada de referência, com 234 triplas, tem F1 de 88,8. As duas primeiras opções e a do corretor não mudam nenhuma das 234 triplas da rodada de referência. Sem juiz nas recapturas, a precisão cai, e parte dos erros inverte o sentido da frase: `(nós; desmatar; caatinga)` sai de um trecho que fala em deixar de desmatar.

**A rodada de referência usa o juiz em todas as triplas e nenhum desses cortes** (`juiz_nas_recapturas: true`, `fila_exige_nome: false` e as duas listas vazias). Os resultados auditados deste README, inclusive o F1 de 92,3%, valem para ela, não para a configuração padrão.

## Rede (SVO + LLM)

**Rede interativa:** <https://douglasfragoso.github.io/network-science-ppgec/> (publicada pelo workflow `.github/workflows/pages.yml` a partir de `site/index.html`, cópia do `rede_interativa.html` da rodada de referência).

A página filtra a rede por um ou mais verbos e por período (mês inicial e final), e os dois se combinam. Com filtro, peso, grau, tendência agente, lista de nós e contadores são recalculados só com as triplas que restam; os nós não mudam de lugar, e tamanho e espessura passam à escala das triplas filtradas. Clicar numa aresta mostra as sentenças de origem em ordem cronológica, com a data do post. O link guarda a seleção e os filtros: `#no=pernambuco&verbo=transformar&de=2024-01&ate=2024-12`.

198 triplas de 46 posts, 181 nós e 178 pares. A persona é sujeito de 54% das triplas (43% no SVO). Sem a persona, os grupos do Louvain se repetem entre sementes e no bootstrap de posts, mas não superam o modelo nulo de grau preservado (z = 1,46 no SVO + LLM e −0,07 no SVO, abaixo de 2): nas duas versões a rede é uma estrela com pequenos componentes.

A densidade (arestas ÷ arestas possíveis) é calculada no notebook 03, mas não é usada na comparação: numa rede esparsa ela cai com o número de nós (0,0060 no SVO e 0,0055 no SVO + LLM, que tem mais arestas) e não diz nada sobre a estrela. A forma aparece nos componentes: sem a persona, a rede se parte em 28 componentes nas duas versões, o maior com 31 nós (SVO) e 30 (SVO + LLM).

![Rede narrativa: nós de maior grau ponderado](imagens/rede_narrativa.png)

<details>
<summary>Rede completa (181 nós)</summary>

![Rede narrativa completa](imagens/rede_completa.png)

</details>

<details>
<summary>Ego-network da persona</summary>

![Ego-network da persona](imagens/rede_ego_persona.png)

</details>

Na rede padrão, `grafo.unificar_persona` reúne a primeira pessoa e os nomes da governadora, e `grafo.excluir_no_temporal` remove nós temporais. A extração bruta mantém os nós e as flags para auditoria.

## Instalação

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt          # inclui o modelo pt_core_news_lg
.venv/Scripts/python -m ipykernel install --user --name instagram-narrativa --display-name "Python (instagram-narrativa)"
.venv/Scripts/python -m ipykernel install --prefix .venv --name python3 --display-name "Python 3"  # kernel headless local
```

Se a pasta do projeto mudar de lugar, rode de novo os dois comandos `ipykernel install`: os kernels guardam o caminho do Python.

## Execução

1. `01-preprocessing/notebooks/01_preprocessing.ipynb` — Restart & Run All.
2. `02-analise-narrativa/notebooks/00_setup.ipynb` — verificação do ambiente.
3. `02-analise-narrativa/notebooks/01_extracao_svo.ipynb` — a amostra é definida em `02-analise-narrativa/configs/params.yaml`:
   ```yaml
   amostra:
     governadores: [Raquel Lyra]   # ou `all`
     n_posts: 50                   # ou null
     seed: 42
   etapas:
     extracao_llm: true            # false = a rede usa só as triplas do SVO
   ```
   Os resultados deste README são os da rodada de referência em `02-analise-narrativa/data/output/raquellyra_50_20261126_232259` (SVO) e `..._llm_20261126_233110` (SVO + LLM).
4. `notebooks/02_extracao_llm.ipynb` — só roda com `etapas.extracao_llm: true` (também há a linha de comando: `python pipeline_llm.py --help`, dentro de `02-analise-narrativa/`). Chama a API do LLM (padrão: Gemma 4 31B com raciocínio na nuvem do Ollama, chave em `OLLAMA_API_KEY`; GPT opcional com `OPENAI_API_KEY`). A rodada de referência fez 665 chamadas, 3 simultâneas, em cerca de 7,4 min; a configuração padrão pede 489. As respostas ficam em cache e rodar de novo continua de onde parou. **O texto dos posts sai da máquina.**
5. `notebooks/03_rede_narrativa.ipynb` — rede das triplas da extração LLM; com a etapa desligada, a rede usa as do SVO.
6. `notebooks/04_avaliacao.ipynb` — mede o SVO e a extração LLM contra o gabarito da amostra da rede. A parte do LLM lê o cache indicado em `extracao_llm.notebook_avaliacao.cache_inicial`.

Testes: `cd 02-analise-narrativa && ../.venv/Scripts/python -m pytest tests -q`.

## Validação

O gabarito é o da **amostra da rede**, em `02-analise-narrativa/data/gabaritos/amostra_rede/` (`gold.csv` com **246 relações em 47 posts**, `posts.csv`, `revisao_gold.csv`, `vereditos.csv`, `versoes.csv`). Foi anotado só a partir do texto, pelo [guia de anotação](02-analise-narrativa/data/gabaritos/GUIA_ANOTACAO.md), e auditado: anotação, triplas do SVO e triplas do SVO + LLM foram misturadas sem indicar a fonte, dois juízes independentes julgaram cada item (κ 0,836) e um revisor decidiu as divergências e as relações que faltavam. As 10 relações corretas que o SVO + LLM extraiu e a anotação não tinha entraram no gabarito (`veredito = incluir` em `revisao_gold.csv`).

`vereditos.csv` guarda o veredito de cada tripla avaliada (`correta`, `no_diferente`, `errada`, `duvidosa`). Certas = correta + nó diferente (relação certa, nó escrito de outra forma); duvidosa conta como erro. Precision por tripla (certas ÷ extraídas); recall por relação do gabarito (achadas ÷ 246).

F1 pelo julgamento auditado (`versoes.csv`; IC 95% por bootstrap por post):

| Versão | Extraídas | Certas | Erradas | Perdidas | P | R | F1 |
|---|---:|---:|---:|---:|---:|---:|---|
| SVO sem regras | 80 | 45 | 35 | 201 | 56,2 | 18,3 | 27,6 |
| SVO com regras | 170 | 118 | 52 | 129 | 69,4 | 47,6 | 56,4 (49,5–62,6) |
| SVO + LLM | 234 | 222 | 12 | 25 | 94,9 | 89,8 | **92,3** (88,8–94,9) |

As regras somam +28,8 pp e a extração LLM +35,8 pp (IC 95% 29,4–42,8, bootstrap pareado por post). O SVO é medido sem os erros do parser (170 triplas) e o SVO + LLM nas 234 triplas finais.

O cálculo está em `avaliacao_auditada.py`, e o notebook 04 mostra essa medida na seção 4. Para outra rodada:

```bash
cd 02-analise-narrativa
python avaliacao_auditada.py nova=<pasta>/triplas_finais.csv --posts-da-medida --pendentes pendentes.csv
```

Tripla sem par no gabarito e sem veredito conta como erro e vai para `pendentes.csv`; depois de julgada, entra em `vereditos_novos.csv`. Os 39 vereditos que já estão lá vêm de rodadas com menos chamadas ou com outro modelo na recaptura e foram dados por **um só leitor (LLM)**, sem o segundo juiz nem o revisor de `vereditos.csv`.

As seções 1 a 3 do notebook 04 usam pareamento automático, mais estrito: uma relação certa com o nó escrito de outra forma conta como erro.

### Por que relações se perdem

| SVO (129 perdidas) | n | SVO + LLM (25 perdidas) | n |
|---|---:|---|---:|
| Parser não ligou sujeito e/ou objeto ao verbo | 65 | Verbo saiu com outro sujeito ou objeto | 8 |
| Verbo saiu com outro sujeito ou objeto | 36 | Particípio sem agente não vira passiva | 7 |
| Particípio sem agente não vira passiva | 20 | Verbo foi ao LLM e a relação não voltou | 6 |
| Tripla certa extraída, mas uma regra da rede a tirou | 7 | Juiz reprovou a tripla certa | 3 |
| spaCy não reconheceu o verbo | 1 | spaCy não reconheceu o verbo | 1 |

### Qualidade da rede

A rede ideal são as 201 relações do gabarito que passam pelos mesmos filtros da rede. IC 95% por bootstrap por post (2.000 reamostras, como na extração).

| | SVO + regras | SVO + LLM |
|---|---:|---:|
| Triplas na rede | 146 | 198 |
| Certas (corretas + nó diferente) | 104 (71%): 92 + 12 | 188 (95%): 179 + 9 |
| Erradas (inclui duvidosas) | 42 (29%): 41 + 1 | 10 (5%): 7 + 3 |
| Precision da rede | 71,2% (62,9–79,5) | 94,9% (91,6–97,5) |
| Recall (cobertura da rede ideal) | 102 de 201: 50,7% (41,2–59,4) | 188 de 201: 93,5% (88,9–97,1) |
| F1 da rede | 59,3% (50,8–66,8) | **94,2%** (91,0–96,9) |

O F1 da rede sobe +35,0 pp com o LLM (IC 95% 27,7–43,0, bootstrap pareado por post): os intervalos das duas versões não se sobrepõem.

**Limites.** Juízes e revisor são o mesmo modelo e a anotação de partida também é de LLM; a amostra não é cega; falta a conferência humana (planilha `revisao_gold.csv`, segundo anotador e concordância). Quatro das 10 relações incluídas são outra leitura de uma relação já anotada no mesmo post (`eu`/`nós` em levar café e titular patrimônio; `iniciativa`/`nós` em sensibilizar trade; `[agente implícito]`/`tibério césar` em prestar serviço), o que conta a mesma relação duas vezes no recall. `validacao_svo.csv` (saída do notebook 01) lista as triplas da amostra, passivas primeiro, para conferir `svo_correto` e `avp_correto`.
