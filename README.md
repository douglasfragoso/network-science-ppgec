# Análise narrativa computacional — Raquel Lyra no Instagram (2023–2025)

Pipeline em Python para extrair **quem faz o quê a quem** de posts de Instagram em português brasileiro, via triplas Sujeito-Verbo-Objeto (SVO) com tratamento explícito de voz passiva, e representar as narrativas como redes dirigidas e ponderadas.

Projeto de pesquisa (UPE). Extração em dois níveis (SVO por regras e extração com LLM) nos 2.617 posts de Raquel Lyra (PE) de 2023 a 2025. A qualidade é medida numa amostra de 50 posts, contra um gabarito auditado de 246 relações.

**Rede interativa do corpus completo:** <https://douglasfragoso.github.io/network-science-ppgec/>

**Modelo treinado (Qwen 2B + LoRA):** <https://huggingface.co/douglas0531/qwen-2B-SVO-extractor>

## Pergunta de pesquisa

Em que medida a combinação de um extrator Sujeito-Verbo-Objeto (SVO) baseado em regras e de etapas com LLM (recapturar as relações que o SVO perdeu e julgar automaticamente as triplas) recupera as relações narrativas (quem faz o quê a quem) em posts do Instagram, em comparação com o SVO sozinho?

A voz passiva é convertida para a estrutura Agente-Verbo-Paciente (AVP):

```text
SVO sintático:  a escola → foi entregue → pelo governo
AVP analítico:  governo  → entregar     → escola
```

## Dados

| Governadora | UF | Posts coletados | Após a limpeza (corpus completo) | Amostra da avaliação |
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
Corpus → Pré-processamento → Extração SVO → Regras da rede (erros do parser)
       → 1ª recaptura: Qwen 2B + LoRA, nesta máquina
       → Juiz: Gemma 4 31B, nas triplas do SVO e nas do Qwen
       → Corretor: Gemma 4 31B, nas reprovadas
       → 2ª recaptura: Gemma 4 31B, nos verbos ainda sem tripla aprovada
       → Filtros da rede → Rede
```

As regras de erro do parser são aplicadas antes do LLM para escolher onde ele recaptura: vão à recaptura as sentenças com verbo sem tripla aproveitada. As triplas corrigidas e as da segunda recaptura entram sem passar pelo juiz, só com os ajustes e as regras de código.

| Passo | Notebook ou módulo | Entrada → saída |
|---|---|---|
| Pré-processamento | `01-preprocessing/notebooks/01_preprocessing.ipynb` | `docs/Datasets/*/*.csv` → `corpus_limpo.csv`, `retencao_por_governador.csv` |
| Extração SVO | `02-analise-narrativa/notebooks/01_extracao_svo.ipynb` (`svo_utils.py`) | corpus limpo → `triplets.csv`, `posts.csv`, `narrativas_agregadas.csv`, `validacao_svo.csv` |
| Extração LLM (liga/desliga) | `notebooks/02_extracao_llm.ipynb` (`pipeline_llm.py`, `extracao.py`, `llm_cliente.py`) | `triplets.csv` → `triplets_llm.csv`, `triplas_julgadas.csv`, `correcoes.csv`, `resultado.json`, cache das respostas |
| Rede | `notebooks/03_rede_narrativa.ipynb` (`rede_utils.py`) | triplas → `metricas_nos.csv`, `rede_narrativa.png`, `rede_narrativa_completa.png`, `rede_ego_*.png`, `rede.graphml`, `rede_interativa.html` |
| Avaliação | `notebooks/04_avaliacao.ipynb` (`avaliacao_svo.py`; `avaliacao_auditada.py` calcula o F1 divulgado) | triplas × gabarito → resumo, detalhe e causas de erro |

### O que é capturado e o que o filtro faz

Os números desta seção são da amostra de 50 posts. "SVO + LLM" é a rodada de referência da avaliação, com o Gemma em todas as etapas.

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

### Opções da extração com LLM

Ficam em `extracao_llm`, no `params.yaml`:

| Opção | Padrão | Efeito |
|---|---|---|
| `recaptura_local` | `ollama:svo-recaptura-qwen2b:v1` | Modelo da primeira recaptura, no Ollama desta máquina. `null` = o Gemma da nuvem |
| `juiz_na_recaptura` | `true` | O juiz lê as triplas da primeira recaptura. `false` = elas entram direto |
| `juiz_na_segunda_recaptura` | `false` | O juiz lê as triplas da segunda recaptura |
| `conferir_corrigidas` | `false` | A tripla corrigida volta ao juiz, em até 2 rodadas |
| `fila_exige_nome` | `true` | Sentença sem substantivo, nome próprio, pronome ou numeral não vai à recaptura |
| `verbos_fora_da_fila` | ligação, `ir`, `vir`, `acontecer`, `poder`, `dever` | Sentença em que todos os verbos a recuperar estão na lista não vai à recaptura |
| `corretor_ignora_motivos` | locução, bordão, crédito, legenda... | Tripla reprovada por motivo sem conserto não vai ao corretor |

**Ligar ou desligar o juiz do Qwen:** mude `juiz_na_recaptura`, ou use `--juiz-na-recaptura` e `--no-juiz-na-recaptura` na linha de comando. O notebook 02 mostra qual está valendo. O gasto e o F1 de cada forma estão em [Gasto e qualidade](#gasto-e-qualidade).

A tripla que entra sem juiz fica marcada com `juiz_resposta = sem juiz`.

**A rodada de referência da avaliação, com F1 de 92,3%, usa o Gemma em todas as etapas, o juiz em todas as triplas e nenhum corte** (`recaptura_local: null`, as três opções do juiz em `true`, `fila_exige_nome: false` e as duas listas vazias). São dela os números da [rede da amostra](#amostra-de-50-posts) e da [validação](#validação). A rede do corpus completo usa a configuração padrão da tabela acima.

### O prompt de cada recaptura

| Configuração | 1ª recaptura | 2ª recaptura |
|---|---|---|
| Padrão (Qwen + Gemma) | `recaptura_local.md`: curto, sem exemplos, o texto do treino do Qwen | `recaptura.md`: regras e 15 exemplos |
| Só Gemma | `recaptura.md` | `recaptura.md` |

Mesmo com o mesmo arquivo, a entrada muda. A 1ª recebe as frases com verbo sem tripla e as triplas do SVO. A 2ª recebe só as frases com verbo ainda sem tripla aprovada, com as triplas aprovadas até ali e as reprovadas, cada uma com o motivo do juiz.

### Como rodar só com o Gemma

Não precisa do Qwen nem de GPU. Em `02-analise-narrativa/configs/params.yaml`:

```yaml
extracao_llm:
  recaptura_local: null           # o Gemma faz também a 1ª recaptura
```

Assim os cortes de chamadas continuam ligados. Para a versão sem cortes, a de maior F1, mude também:

```yaml
  fila_exige_nome: false
  verbos_fora_da_fila: []
  corretor_ignora_motivos: []
  juiz_na_segunda_recaptura: true
  conferir_corrigidas: true
```

**Gasto estimado com a API do Ollama** (Gemma 4 31B):

| Configuração | Consultas à API | Corpus completo (2.617 posts) | Por mil posts | F1 na amostra |
|---|---:|---:|---:|---:|
| Só regras (`etapas.extracao_llm: false`) | 0 | US$ 0 | US$ 0 | 56,7 |
| Qwen + Gemma, sem o juiz no Qwen | 17.700 | US$ 14 | US$ 5,3 | 85,7 |
| **Qwen + Gemma (padrão)** | 24.400 | US$ 19 | US$ 7,3 | 89,9 |
| Só Gemma, com cortes | 26.900 | US$ 22 | US$ 8,4 | 90,9 |
| Só Gemma, sem cortes | 37.300 | US$ 30 | US$ 11,5 | 92,5 |

O padrão custou de fato **US$ 16,38** no corpus completo (US$ 6,3 por mil posts), 14% abaixo da estimativa. O Qwen roda no Ollama desta máquina, sem custo de API. O preço usado está em [Gasto e qualidade](#gasto-e-qualidade); ele pode mudar, e posts mais longos custam mais.

### Modelo local da recaptura

O Qwen 2B treinado roda no [Ollama](https://ollama.com) com o nome `svo-recaptura-qwen2b:v1`. O arquivo tem 2 GB e está no [Hugging Face](https://huggingface.co/douglas0531/qwen-2B-SVO-extractor), com o LoRA separado:

```bash
ollama pull hf.co/douglas0531/qwen-2B-SVO-extractor
ollama cp hf.co/douglas0531/qwen-2B-SVO-extractor svo-recaptura-qwen2b:v1
```

O modelo não vai em nenhuma pasta do projeto: o Ollama o guarda na pasta dele, `~/.ollama/models` (no Windows, `C:\Users\<usuário>\.ollama\models`), ou na indicada pela variável `OLLAMA_MODELS`. O projeto o chama só pelo nome, definido em `recaptura_local`.

Para instalar sem o `ollama pull`, baixe `recaptura-q8_0.gguf` e `Modelfile` do Hugging Face para uma mesma pasta, fora do repositório, e rode dentro dela:

```bash
ollama create svo-recaptura-qwen2b:v1 -f Modelfile
```

O notebook 00 confere se o modelo responde. Se o Ollama estiver fechado ou sem o modelo, a extração para com um aviso, em vez de trocar de modelo sozinha. Sem o modelo, use `recaptura_local: null`: a recaptura volta ao Gemma e passa a gastar API. As respostas da amostra de 50 posts estão no cache versionado, então ela roda mesmo sem o modelo.

O modelo usa o próprio prompt, `configs/prompts/recaptura_local.md`, que é o texto do treino. Mudar esse texto exige treinar de novo.

## Rede (SVO + LLM)

### Corpus completo

[![Rede interativa do corpus completo](imagens/rede_corpus_completo.png)](https://douglasfragoso.github.io/network-science-ppgec/)

**Rede interativa:** <https://douglasfragoso.github.io/network-science-ppgec/>, publicada pelo workflow `.github/workflows/pages.yml` a partir de `site/index.html`.

| | Corpus completo |
|---|---:|
| Posts lidos | 2.617 (jan/2023 a out/2025) |
| Triplas finais | 12.905 |
| Fora pelos filtros da rede | 1.299 |
| **Triplas na rede** | **11.606**, de 2.371 posts |
| Nós | 2.492 |
| Pares | 5.743 |

As 12.905 triplas estão em [`triplets_llm.csv`](02-analise-narrativa/data/output/raquellyra_all_20261227_012328_llm_20261228_190041/triplets_llm.csv), com a sentença, a data e a etapa de origem de cada uma. Na mesma pasta ficam as métricas dos nós e o resumo da rodada (`resultado.json`).

O juiz leu 13.448 triplas e reprovou 3.752 (27,9%). O corretor recuperou 1.611, e a segunda recaptura trouxe 1.598; essas duas entram sem passar pelo juiz.

A persona é sujeito de 55% das triplas da rede. Sem ela, restam 1.875 nós, e 1.684 deles formam um só componente. A modularidade fica acima do modelo nulo de grau preservado (Q = 0,479; z = 7,84), mas os grupos do Louvain mudam entre sementes (ARI 0,37) e no bootstrap de posts (ARI 0,19). Por isso, o projeto não os trata como comunidades estáveis.

**Limite:** não há gabarito para o corpus completo. O F1 deste README vale só para a amostra.

### A página interativa

A página filtra a rede por um ou mais verbos e por período (mês inicial e final), e pode excluir meses avulsos (ex.: tudo menos jan/2024); os três se combinam. Com filtro, peso, grau, tendência agente, lista de nós e contadores são recalculados só com as triplas que restam; os nós não mudam de lugar, e tamanho e espessura passam à escala das triplas filtradas. Clicar num nó mostra o que ele faz, o que sofre e as frases de todos os seus posts. Clicar numa aresta mostra os verbos do par, quantas frases diferentes o sustentam e as sentenças de origem em ordem cronológica, com a data do post. Acima de 500 nós (`grafo.pagina`), as posições já vêm calculadas e a página abre com os 150 nós de maior grau; o seletor **Mostrar** traz mais, e a busca e os filtros valem para a rede inteira. A lista de nós abre com os 20 de maior grau e cresce de 20 em 20. O link guarda a seleção e os filtros: `#no=pernambuco&verbo=transformar&de=2024-01&ate=2024-12&fora=2024-10`.

### Amostra de 50 posts

Rede da rodada de referência da avaliação: 198 triplas de 46 posts, 181 nós e 178 pares. A persona é sujeito de 54% das triplas (43% no SVO). Sem a persona, os grupos do Louvain se repetem entre sementes e no bootstrap de posts, mas não superam o modelo nulo de grau preservado (z = 1,46 no SVO + LLM e −0,07 no SVO, abaixo de 2): nas duas versões a rede é uma estrela com pequenos componentes.

A densidade (arestas ÷ arestas possíveis) é calculada no notebook 03, mas não é usada na comparação: numa rede esparsa ela cai com o número de nós (0,0060 no SVO e 0,0055 no SVO + LLM, que tem mais arestas) e não diz nada sobre a estrela. A forma aparece nos componentes: sem a persona, a rede se parte em 28 componentes nas duas versões, o maior com 31 nós (SVO) e 30 (SVO + LLM).

![Rede narrativa: nós de maior grau ponderado](imagens/rede_narrativa.png)

<details>
<summary>Todos os 181 nós da amostra</summary>

![Todos os nós da amostra](imagens/rede_completa.png)

</details>

<details>
<summary>Ego-network da persona</summary>

![Ego-network da persona](imagens/rede_ego_persona.png)

</details>

Na rede padrão, `grafo.unificar_persona` reúne a primeira pessoa e os nomes da governadora, e `grafo.excluir_no_temporal` remove nós temporais. `grafo.lemas_corrigidos` leva ao infinitivo os verbos que o lematizador errou (`quer` → `querer`), só na rede. A extração bruta mantém os nós e as flags para auditoria.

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
2. `02-analise-narrativa/notebooks/00_setup.ipynb` — verificação do ambiente e do modelo local.
3. `02-analise-narrativa/notebooks/01_extracao_svo.ipynb` — a amostra é definida em `02-analise-narrativa/configs/params.yaml`:
   ```yaml
   amostra:
     governadores: [Raquel Lyra]   # ou `all`
     n_posts: 50                   # ou null
     seed: 42
   etapas:
     extracao_llm: true            # false = a rede usa só as triplas do SVO
   ```
   Com `n_posts: null`, roda o corpus completo.

   Estão versionadas a extração SVO da amostra, em `02-analise-narrativa/data/output/raquellyra_50_20261126_232259`, e as triplas finais do corpus completo, em `..._all_20261227_012328_llm_20261228_190041`. A saída SVO + LLM da amostra, que é a rodada de referência da avaliação, está no [histórico do repositório](https://github.com/douglasfragoso/network-science-ppgec/tree/ffbf008/02-analise-narrativa/data/output/raquellyra_50_20261126_232259_llm_20261126_233110).
4. `notebooks/02_extracao_llm.ipynb` — só roda com `etapas.extracao_llm: true` (também há a linha de comando: `python pipeline_llm.py --help`, dentro de `02-analise-narrativa/`). Chama a API do LLM (padrão: Gemma 4 31B com raciocínio na nuvem do Ollama, chave em `OLLAMA_API_KEY`; GPT opcional com `OPENAI_API_KEY`). A primeira recaptura roda no Qwen, nesta máquina ([Modelo local da recaptura](#modelo-local-da-recaptura)). Nos 50 posts, a configuração padrão pede 446 respostas à API, cerca de 9 por post; a rodada de referência fez 665 chamadas, 3 simultâneas, em cerca de 7,4 min. As respostas ficam em cache e rodar de novo continua de onde parou. **O texto dos posts sai da máquina** no juiz, no corretor e na segunda recaptura.
5. `notebooks/03_rede_narrativa.ipynb` — rede das triplas da extração LLM; com a etapa desligada, a rede usa as do SVO. O nome mostrado na página vem de `grafo.pagina.titulo`. Para publicar, copie o `rede_interativa.html` da pasta de saída para `site/index.html`.
6. `notebooks/04_avaliacao.ipynb` — mede o SVO e a extração LLM contra o gabarito da amostra da rede. Compara a rodada de referência com a configuração padrão, com o juiz do Qwen ligado e desligado. A parte do LLM lê o cache indicado em `extracao_llm.notebook_avaliacao.cache_inicial`.

Testes: `cd 02-analise-narrativa && ../.venv/Scripts/python -m pytest tests -q`.

## Gasto e qualidade

Projeção para o corpus completo da Raquel Lyra (2.617 posts), a partir dos 45 posts da medida. O F1 é o auditado, nesses mesmos 45 posts.

| | spaCy + Gemma 4 31B, sem cortes | spaCy + Gemma 4 31B, com cortes | **spaCy + Qwen 2B + LoRA + Gemma 4 31B (padrão)** | O mesmo, sem o juiz no Qwen |
|---|---:|---:|---:|---:|
| Custo | US$ 30 | US$ 22 | **US$ 19 (−37%)** | US$ 14 (−53%) |
| Consultas ao Gemma | 37.300 | 26.900 | **24.400** | 17.700 |
| Tokens de entrada | 140 milhões | 104 milhões | 86 milhões | 64 milhões |
| Tokens de saída | 26 milhões | 18,5 milhões | 17,5 milhões | 12,5 milhões |
| Tempo de Gemma | cerca de 7 h | cerca de 5 h | cerca de 4,5 h | cerca de 3,3 h |
| Consultas nos 45 posts | 641 | 462 | 419 | 304 |
| Custo nos 45 posts | US$ 0,52 | US$ 0,38 | US$ 0,33 | US$ 0,24 |
| Precisão | 95,0 | 91,3 | 91,6 | 84,9 |
| Recall | 90,0 | 90,5 | 88,3 | 86,6 |
| **F1 auditado** (IC 95%) | **92,5** | 90,9 | **89,9** (86,9–92,6) | 85,7 (81,3–89,6) |

- **Medido no corpus completo** (28/12/2026, configuração padrão): 22.827 consultas pagas, cerca de 4,4 h de Gemma e **US$ 16,38**, calculados pelos tokens de cada resposta. Nenhuma resposta veio vazia.
- **Quem poupa:** a maior parte da economia vem dos cortes (`fila_exige_nome`, `verbos_fora_da_fila`, `corretor_ignora_motivos` e o juiz fora das recapturas). O Qwen tira da nuvem a primeira recaptura, mas o juiz passa a ler as triplas dele.
- **Quanto se perde:** contra a rodada de referência, o padrão perde 2,3 pontos de F1 (IC 95% 0,2 a 4,7). Desligar o juiz do Qwen custa mais 4,2 (1,6 a 7,2).
- **Triplas sem veredito:** 5 no padrão e 9 sem o juiz do Qwen, contadas como erro.
- **92,3 e 92,5:** a rodada de referência tem F1 de 92,3 nos 47 posts e também nestes 45. O 92,5 é a mesma configuração refeita com o código atual, que extrai triplas um pouco diferentes.
- **De onde vem o custo:** preço do [Gemma 4 31B no Ollama](https://ollama.com/library/gemma4:31b-cloud) em 26/12/2026, US$ 0,14 por milhão de tokens de entrada e US$ 0,40 de saída. É estimativa: os tokens vêm da média das consultas pagas, supõe-se que o raciocínio é cobrado como saída, e o desconto de cache do Ollama não entra. O tempo supõe 3 consultas simultâneas.
- **Tempo do Qwen:** cerca de meia hora para as 8.051 frases do corpus completo, numa GPU de 4 GB, sem custo de API.

## Como o Qwen foi treinado

| Item | Valor |
|---|---|
| Modelo base | [Qwen3.5-2B](https://huggingface.co/Qwen/Qwen3.5-2B) (Apache 2.0), carregado em 4 bits |
| Método | LoRA: r=16, alpha=32, dropout 0,05 |
| Tarefa | recebe a frase, a anterior, os verbos e as triplas já extraídas; responde as que faltam ou `NENHUMA` |
| Épocas | 3; a 3ª escolhida pelo F1 nos posts de validação (57, 67 e 71) |
| Taxa de aprendizado, lote, semente | 2e-4, 16, 42 |
| Tempo de treino | 79 minutos, numa GPU de 4 GB |
| Modelo publicado | [douglas0531/qwen-2B-SVO-extractor](https://huggingface.co/douglas0531/qwen-2B-SVO-extractor) (Apache 2.0) |
| Uso | LoRA unido à base e quantizado em 8 bits (GGUF) para o Ollama; F1 de validação igual ao do modelo treinado (71,4) |

**Datasets**

| Fonte, em exemplos (triplas) | Tipo de texto | Treino | Validação | Teste | Total |
|---|---|---:|---:|---:|---:|
| [PropBank.Br](https://huggingface.co/datasets/liaad/Propbank-BR) (MIT) | notícia | 1.047 (800) | 50 (22) | 100 (57) | 1.197 (879) |
| [Porttinari-base PropBank](https://sites.google.com/icmc.usp.br/poetisa/porttinari-base-propbank) (CC BY 4.0) | notícia | 928 (801) | 100 (52) | 254 (77) | 1.282 (930) |
| [DANTEStocks](https://github.com/UniversalDependencies/UD_Portuguese-DANTEStocks) (CC BY 4.0) | tweets sobre bolsa | 975 (670) | 50 (27) | 100 (46) | 1.125 (743) |
| Posts de outros governadores, anotados com LLM neste projeto | Instagram | 903 (1.040) | 79 (58) | 74 (48) | 1.056 (1.146) |
| Raquel Lyra, outros posts | Instagram | **0** | 0 | 379 (211) | 379 (211) |
| **Total** | | **3.853 (3.311)** | **279 (159)** | **907 (439)** | **5.039 (3.909)** |

A amostra de 50 posts da Raquel Lyra (134 frases) é outra medida, só de teste, e fica fora do total. Dos três corpora públicos foi usada só uma parte, para equilibrar as fontes.

Em 1.511 exemplos de treino (39%), a resposta é `NENHUMA`. Nenhum post da Raquel Lyra entrou no treino. As triplas dos três corpora públicos foram convertidas das anotações originais (papéis semânticos nos PropBanks, sintaxe no DANTEStocks) para o formato deste projeto.

**F1 só da recaptura, por conjunto**

| PropBank.Br | Posts de validação | Outros governadores | Porttinari-base PropBank | DANTEStocks | Raquel Lyra, outros posts |
|---:|---:|---:|---:|---:|---:|
| 72,5 | 71,4 | 61,7 | 60,8 | 57,5 | 55,9 |

**Regras + primeira recaptura na amostra da Raquel Lyra** (45 posts, pareamento automático, sem juiz)

| Modelo | Triplas novas | Certas | F1 |
|---|---:|---:|---:|
| Só as regras | – | – | 53,7 |
| Qwen 4B sem treino | 140 | 43 (31%) | 55,7 |
| **Qwen 2B + LoRA** | 85 | **55 (65%)** | **67,2** |
| Gemma 4 31B | 86 | 72 (84%) | 74,2 |

As duas tabelas de F1 são do modelo treinado, antes da conversão para o Ollama. Na conversão, 192 de 213 respostas saíram idênticas.

**Ressalvas.** Foi um treino só, então a variação entre treinos não foi medida. A medida usa 45 posts de uma governadora. As anotações dos posts nasceram de LLM, e as triplas novas das versões com cortes e com o Qwen foram julgadas por um só leitor (LLM), sem o segundo juiz nem o revisor da auditoria original.

**Referências dos corpora**

- Freitas, C.; Pardo, T. A. S. (2024). PropBank e anotação de papéis semânticos para a língua portuguesa: o que há de novo? *STIL 2024*, 118–128. (Porttinari-base PropBank)
- Di Felippo, A.; Nunes, M. G. V.; Barbosa, B. K. S. (2024). A Dependency Treebank of Tweets in Brazilian Portuguese: Syntactic Annotation Issues and Approach. *STIL 2024*. (DANTEStocks)
- PropBank.Br, na versão publicada pelo LIAAD/INESC TEC no Hugging Face.

## Validação

O gabarito é o da **amostra da rede**, em `02-analise-narrativa/data/gabaritos/amostra_rede/` (`gold.csv` com **246 relações em 47 posts**, `posts.csv`, `revisao_gold.csv`, `vereditos.csv`, `versoes.csv`). Foi anotado só a partir do texto, pelo [guia de anotação](02-analise-narrativa/data/gabaritos/GUIA_ANOTACAO.md), e auditado: anotação, triplas do SVO e triplas do SVO + LLM foram misturadas sem indicar a fonte, dois juízes independentes julgaram cada item (κ 0,836) e um revisor decidiu as divergências e as relações que faltavam. As 10 relações corretas que o SVO + LLM extraiu e a anotação não tinha entraram no gabarito (`veredito = incluir` em `revisao_gold.csv`).

`vereditos.csv` guarda o veredito de cada tripla avaliada (`correta`, `no_diferente`, `errada`, `duvidosa`). Certas = correta + nó diferente (relação certa, nó escrito de outra forma); duvidosa conta como erro. Precision por tripla (certas ÷ extraídas); recall por relação do gabarito (achadas ÷ 246).

F1 pelo julgamento auditado (`versoes.csv`; IC 95% por bootstrap por post):

| Versão | Extraídas | Certas | Erradas | Perdidas | P | R | F1 |
|---|---:|---:|---:|---:|---:|---:|---|
| SVO sem regras | 80 | 45 | 35 | 201 | 56,2 | 18,3 | 27,6 |
| SVO com regras | 170 | 118 | 52 | 129 | 69,4 | 47,6 | 56,4 (49,5–62,6) |
| SVO + LLM | 234 | 222 | 12 | 25 | 94,9 | 89,8 | **92,3** (88,8–94,9) |

**Com o Qwen na primeira recaptura**

A tabela acima é a rodada de referência, só com o Gemma. Esta compara todas as configurações nos mesmos 45 posts (231 relações do gabarito):

| Versão | Extraídas | Certas | Erradas | Perdidas | P | R | F1 (IC 95%) |
|---|---:|---:|---:|---:|---:|---:|---|
| SVO com regras | 162 | 112 | 50 | 120 | 69,1 | 48,1 | 56,7 (49,4–63,2) |
| Só Gemma (referência) | 221 | 209 | 12 | 23 | 94,6 | 90,0 | 92,3 (88,8–95,4) |
| **Qwen 2B + LoRA + Gemma (padrão)** | 225 | 206 | 19 | 27 | 91,6 | 88,3 | **89,9** (86,9–92,6) |
| O mesmo, sem o juiz no Qwen | 238 | 202 | 36 | 31 | 84,9 | 86,6 | 85,7 (81,3–89,6) |

São 45 posts porque ficam fora os de `posts_fora_da_medida`, entre eles os usados como exemplo nos prompts. Das 19 erradas do padrão, 5 são triplas ainda sem veredito. A rede do corpus completo usa a configuração padrão.

Na primeira tabela, as regras somam +28,8 pp e a extração LLM +35,8 pp (IC 95% 29,4–42,8, bootstrap pareado por post). O SVO é medido sem os erros do parser (170 triplas) e o SVO + LLM nas 234 triplas finais.

O cálculo está em `avaliacao_auditada.py`, e o notebook 04 mostra essa medida na seção 4. Para outra rodada:

```bash
cd 02-analise-narrativa
python avaliacao_auditada.py nova=<pasta>/triplas_finais.csv --posts-da-medida --pendentes pendentes.csv
```

Tripla sem par no gabarito e sem veredito conta como erro e vai para `pendentes.csv`; depois de julgada, entra em `vereditos_novos.csv`. Os 39 vereditos que já estão lá vêm de rodadas com menos chamadas ou com outro modelo na recaptura e foram dados por **um só leitor (LLM)**, sem o segundo juiz nem o revisor de `vereditos.csv`.

As seções 1 a 3 do notebook 04 usam pareamento automático, mais estrito: uma relação certa com o nó escrito de outra forma conta como erro.

### Por que relações se perdem

Na rodada de referência (só Gemma):

| SVO (129 perdidas) | n | SVO + LLM (25 perdidas) | n |
|---|---:|---|---:|
| Parser não ligou sujeito e/ou objeto ao verbo | 65 | Verbo saiu com outro sujeito ou objeto | 8 |
| Verbo saiu com outro sujeito ou objeto | 36 | Particípio sem agente não vira passiva | 7 |
| Particípio sem agente não vira passiva | 20 | Verbo foi ao LLM e a relação não voltou | 6 |
| Tripla certa extraída, mas uma regra da rede a tirou | 7 | Juiz reprovou a tripla certa | 3 |
| spaCy não reconheceu o verbo | 1 | spaCy não reconheceu o verbo | 1 |

### Qualidade da rede

Também na rodada de referência. A rede ideal são as 201 relações do gabarito que passam pelos mesmos filtros da rede. IC 95% por bootstrap por post (2.000 reamostras, como na extração).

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

## Uso de IA generativa

Os autores assumem total responsabilidade pelo conteúdo e usaram Claude (Anthropic) para construir o código e redigir este README. Parte da extração das relações foi feita por modelos de linguagem (Qwen 2B ajustado e Gemma 4 31B), como descrito em [Pipeline](#pipeline), e pode haver erros.
