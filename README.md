# Análise narrativa computacional — Raquel Lyra no Instagram (2023–2025)

Pipeline em Python para extrair **quem faz o quê a quem** de posts de Instagram em português brasileiro, via triplas Sujeito-Verbo-Objeto (SVO) com tratamento explícito de voz passiva, e representar as narrativas como redes dirigidas e ponderadas.

Projeto de pesquisa (UPE). MVP com amostra de 50 posts de Raquel Lyra (PE), extração em dois níveis (SVO por regras e extração com LLM), medida contra um gabarito auditado de 236 relações.

## Pergunta de pesquisa

Em que medida o método SVO, com tratamento explícito da voz passiva e validação da conversão para a estrutura Agente-Verbo-Paciente (AVP), permite preservar a interpretabilidade e a aderência aos padrões científicos sociais em análises narrativas de textos curtos em PT-BR?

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

![Pipeline SVO + regras: do corpus à rede e à avaliação, com as contagens da amostra de 50 posts](imagens/pipeline_svo.png)

### Extensão com LLM

A extração LLM entra depois do SVO: recaptura o que ficou de fora e julga as triplas antes da rede.

![Pipeline com a extração LLM: fila de sentenças, recaptura, juiz e corretor](imagens/pipeline.png)

| Passo | Notebook ou módulo | Entrada → saída |
|---|---|---|
| Pré-processamento | `01-preprocessing/notebooks/01_preprocessing.ipynb` | `docs/Datasets/*/*.csv` → `corpus_limpo.csv`, `retencao_por_governador.csv` |
| Extração SVO | `02-analise-narrativa/notebooks/01_extracao_svo.ipynb` (`svo_utils.py`) | corpus limpo → `triplets.csv`, `posts.csv`, `narrativas_agregadas.csv`, `validacao_svo.csv` |
| Extração LLM (liga/desliga) | `notebooks/02_extracao_llm.ipynb` (`pipeline_llm.py`, `extracao.py`, `llm_cliente.py`) | `triplets.csv` → `triplets_llm.csv`, `triplas_julgadas.csv`, `correcoes.csv`, `resultado.json`, cache das respostas |
| Rede | `notebooks/03_rede_narrativa.ipynb` (`rede_utils.py`) | triplas → `metricas_nos.csv`, `rede_narrativa.png`, `rede_narrativa_completa.png`, `rede_ego_*.png`, `rede.graphml`, `rede_interativa.html` |
| Avaliação | `notebooks/04_avaliacao.ipynb` (`avaliacao_svo.py`) | triplas × gabarito → resumo, detalhe e causas de erro |

### O que é capturado e o que o filtro faz

O filtro tem duas etapas, iguais nas duas versões:

1. **Filtro prévio: erros do parser.** Saem objeto via fallback (oblíquo que virou objeto), verbo com 2+ sujeitos ou objetos (ambíguo), nó genérico não resolvido (`que`, `isso`; `quem` fica) e locução verbal. O que sobra é o que se **avalia** e o que vai ao LLM.
2. **Filtros da rede (passo final da criação da rede): a relação pode estar certa, mas não vira aresta.** Saem passiva sem agente, `quem` sem antecedente, nó temporal, número ou medida e autolaço da persona.

| Etapa | Só SVO | SVO + LLM |
|---|---|---|
| Extraídas | 257 | 203 (o filtro prévio já rodou antes do LLM: 257 → 172 aproveitadas, + 86 recapturadas, juiz e corretor) |
| 1. Filtro prévio | 257 → 172 (fallback 59, 2+ 12, genérico 9, locução 5) | 203 → 203 |
| = **Avaliadas** | **172** (F1 57,5%) | **203** (F1 86,1%) |
| 2. Filtros da rede | 172 → 148 (passiva sem agente 11, `quem` 4, temporal 7, número 1, autolaço 1) | 203 → 172 (passiva sem agente 20, `quem` 8, temporal 1, número 2) |
| = **Rede** | **148** triplas, 38 posts, 156 nós, 143 pares | **172** triplas, 44 posts, 166 nós, 156 pares |

A avaliação mede a extração antes dos filtros da rede: 24 triplas do SVO e 31 do SVO + LLM (29 delas corretas) contam na medida, mas não viram aresta. Os dois “172” são conjuntos diferentes. Tripla repetida **não** é removida: soma peso na aresta, que fica mais grossa. “Verbo com 2+ sujeitos ou objetos” é ambiguidade do parser, não repetição.

A fila da recaptura leva ao LLM só as sentenças com algum verbo sem tripla aproveitada (158 de 272), uma sentença por chamada, com a frase anterior como contexto e a lista dos verbos a recuperar. O juiz avalia as triplas aproveitadas do SVO e as da recaptura; as que saíram no filtro prévio não são julgadas.

## Rede (SVO + LLM)

172 triplas de 44 posts, 166 nós e 156 pares.

![Rede narrativa: 28 nós de maior grau ponderado](imagens/rede_narrativa.png)

<details>
<summary>Rede completa (166 nós)</summary>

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
   Reexecutado a partir do corpus atual, o notebook 01 extrai 256 triplas, e não as 257 da rodada final. A diferença está num único post (`18083263813357546`): a limpeza atual preserva o "churrasco..." do texto bruto, enquanto a amostra da rodada final e o gabarito trazem "churrasco..", leitura que gera também `(você, adorar, gente)`. Os resultados deste README são os da rodada final.
4. `notebooks/02_extracao_llm.ipynb` — só roda com `etapas.extracao_llm: true` (também há a linha de comando: `python pipeline_llm.py --help`, dentro de `02-analise-narrativa/`). Chama a API do LLM (padrão: Gemma 4 31B na nuvem do Ollama, chave em `OLLAMA_API_KEY`; GPT opcional com `OPENAI_API_KEY`). Na amostra: 515 chamadas, uma por vez (modo gratuito), em cerca de 22 min. As respostas ficam em cache e rodar de novo continua de onde parou. **O texto dos posts sai da máquina.**
5. `notebooks/03_rede_narrativa.ipynb` — rede das triplas da extração LLM; com a etapa desligada, a rede usa as do SVO.
6. `notebooks/04_avaliacao.ipynb` — mede o SVO e a extração LLM contra o gabarito da amostra da rede. A parte do LLM lê o cache indicado em `extracao_llm.notebook_avaliacao.cache_inicial`.

Testes: `cd 02-analise-narrativa && ../.venv/Scripts/python -m pytest tests -q`.

## Validação

O gabarito é o da **amostra da rede**, em `02-analise-narrativa/data/gabaritos/amostra_rede/` (`gold.csv` com **236 relações em 46 posts**, `posts.csv`, `revisao_gold.csv`, `versoes.csv`). Foi anotado só a partir do texto, pelo [guia de anotação](02-analise-narrativa/data/gabaritos/GUIA_ANOTACAO.md), e auditado: anotação, triplas do SVO e triplas do SVO + LLM foram misturadas sem indicar a fonte, dois juízes independentes julgaram cada item (κ 0,836) e um revisor decidiu as divergências e as relações que faltavam.

F1 pelo julgamento auditado (`versoes.csv`; IC 95% por bootstrap por post):

| Versão | Extraídas | Certas | Erradas | Perdidas | P | R | F1 |
|---|---:|---:|---:|---:|---:|---:|---|
| SVO sem regras | 80 | 45 | 35 | 191 | 56,2 | 19,1 | 28,5 (22,3–34,5) |
| SVO com regras | 171 | 117 | 54 | 119 | 68,4 | 49,6 | 57,5 (50,5–63,6) |
| SVO + LLM | 203 | 189 | 14 | 47 | 93,1 | 80,1 | **86,1** (81,5–90,0) |

As regras somam +29,0 pp e a extração LLM +28,6 pp. O SVO é medido após o filtro prévio (172 triplas, 171 relações distintas) e o SVO + LLM nas 203 triplas finais.

O notebook 04 usa pareamento automático, mais estrito que o julgamento auditado (SVO 52,9; extração LLM 82,0 em 44 posts, fora os usados como exemplo nos prompts).

### Por que relações se perdem

| SVO (119 perdidas) | n | SVO + LLM (47 perdidas) | n |
|---|---:|---|---:|
| Parser não ligou sujeito e/ou objeto ao verbo | 54 | Verbo foi ao LLM e a relação não voltou | 25 |
| Verbo saiu com outro sujeito ou objeto | 36 | Juiz reprovou (6 triplas certas, 3 com nó errado) | 9 |
| Particípio sem agente não vira passiva | 15 | spaCy não reconheceu o verbo | 7 |
| spaCy não reconheceu o verbo | 7 | Verbo ficou com outro sujeito ou objeto | 6 |
| Tripla certa removida por filtro | 7 | | |

**Limites.** Juízes e revisor são o mesmo modelo e a anotação de partida também é de LLM; a amostra não é cega; falta a conferência humana (planilha `revisao_gold.csv`, segundo anotador e concordância). `validacao_svo.csv` (saída do notebook 01) lista as triplas da amostra, passivas primeiro, para conferir `svo_correto` e `avp_correto`.
