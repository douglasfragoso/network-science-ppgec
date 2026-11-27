# Guia de anotação do gabarito SVO

## O que anotar
Uma linha por relação "quem faz o quê a quem" **explícita no texto autoral** do post:
`post_id, sujeito_no, verbo, objeto_no`.

- `sujeito_no` / `objeto_no` = o nó, pela regra do nó: `@mention` literal
  (minúscula) > entidade nomeada inteira em minúscula (`raquel lyra`,
  `recife`) > lema do núcleo nominal em minúscula (`governo`, `escola`,
  `família`). Sem artigo, sem adjetivo.
- `verbo` = infinitivo em minúscula; negado vira `nao-<verbo>` (`nao-ter`).
- **Voz passiva é invertida**: "A escola foi entregue pelo governo" →
  `governo, entregar, escola`. Sem agente: `[agente implícito], entregar, escola`.
- **Particípio reduzido**: com agente (`obras editadas pela CEPE`) → `cepe, editar, obra`; sem agente (`compromisso assumido`) → `[agente implícito], assumir, compromisso`. Vale também para particípio em oração relativa ou adjunto.
- **Sujeito oculto de 1ª pessoa** é anotado: "Assinei o convênio" →
  `eu, assinar, convênio`; "Firmamos convênio" → `nós, firmar, convênio`.
- **3ª pessoa oculta** só se o referente é o sujeito explícito da frase anterior imediata na mesma oração coordenada; senão, não anotar. Sujeito que não aparece no texto não é inventado (`eles` só se o pronome existir).
- **Infinitivo**: "O governo decidiu investir R$ 10 milhões" → `governo, investir, milhão`.
- **Infinitivo da autora em post de 1ª pessoa**: sem sujeito expresso, herda `eu`/`nós` quando a ação é da autora do post (`Participar da 29ª Cavalgada à Pedra do Reino foi uma experiência enriquecedora` → `eu, participar, cavalgada à pedra do reino`; `pense na felicidade de entregar mais um equipamento público` → `nós, entregar, equipamento`). Infinitivo sem sujeito identificável nem ação da autora (`é bom ver…`) não é anotado.
- **Gerúndio adverbial e infinitivo final (`para`/`pra` + infinitivo)**: o sujeito é quem age na oração principal, não o substantivo vizinho (`entregamos obras, beneficiando famílias` → `nós, beneficiar, família`; `assinamos ordem de serviço pra levar mais água` → `nós, levar, água`, não `ordem`; `seguiremos acompanhando a conclusão dos estudos… com o objetivo de melhorar o serviço` → `nós, melhorar, serviço`).
- **Evento × participantes**: quem age é quem pratica a ação, não o evento que a reúne (`O encontro reuniu representantes… para debater propostas` → `encontro, reunir, representante` e `representante, debater, proposta`).
- **Relativa** (`obra que vai fortalecer a região`): o antecedente é o sujeito/objeto. Relativa livre (`quem paga`) usa `quem`.
- **Sujeitos e objetos coordenados**: uma linha para cada. **Verbos coordenados com o mesmo sujeito**: uma linha para cada verbo.
- **Pronomes oblíquos**: `me/te/nos` como objeto direto viram `eu/você/nós`; dativo (`nos deu`, `me conta`) não.
- **Regência exigida** (`participar de`, `contar com`, `chegar a`, `precisar de`, `tratar de`, `depender de`, `agradecer a`, `torcer por`, `acreditar em`, `cuidar de`, `despedir de`): o complemento é objeto. Adjunto (lugar, tempo, meio, modo) não.
- **`ter`** é anotado quando o objeto é coisa possuída ou enumerada (`temos encontros`, `escolas terão acesso`).
- **Cargo ou papel seguido de nome**: o nó é o nome (`o engenheiro Igor Ribeiro assume` → `igor ribeiro`). Cargo sem nome fica o cargo (`o ministro prestigia` → `ministro`).
- **Gênero e número**: singular, com o gênero do texto (`os deputados e deputadas aprovaram` → `deputado` e `deputada`; `governadora` fica `governadora`).
- **Entidade com várias palavras**: o nome inteiro em minúscula (`conferência do pcdob-ba`) quando for nome próprio; senão o lema do núcleo.
- **Nome específico × tipo genérico**: nome que identifica um indivíduo (`Hospital Acrísio Figueira`, `Casa de Nariño`, `Projeto de Lei nº 338/2024`, `Galeria da Liberdade`) é entidade e vira o nome inteiro em minúscula; tipo genérico escrito com maiúscula (`um Projeto de Lei`, `a Ordem de Serviço`, `Centro de Parto Normal`, `Complexo Esportivo`) segue o lema do núcleo (`projeto`, `ordem`, `centro`, `complexo`).
- Valores em dinheiro: objeto = a escala `mil`/`milhão`/`bilhão` (`R$ 10 milhões` → `milhão`); sem escala, `r$` (`R$ 39,5` → `r$`).

## O que NÃO anotar
- Adjuntos de tempo ou lugar como objeto ("em 2023", "no Recife", "aqui").
- Verbos leves e locuções (`fazer parte`, `dar início`, `ter ideia`, `marcar presença`, `tomar posse`, `dar tranquilidade`, `fazer diferença`).
- Expressões idiomáticas e bordões ("foguete não dá ré").
- Vocativos ("Minha gente", "Nego") como sujeito ou objeto.
- Construções reflexivas sem paciente ("se sintam seguros").
- Imperativo ao público (`acompanhem`, `confira`, `dê o play`).
- Hashtags, legendas de foto, créditos.
- Descrição de acessibilidade no fim do texto (`A governadora aparece em cena…`, `Fim da descrição.`).

## Formato
CSV UTF-8 com cabeçalho `post_id,sujeito_no,verbo,objeto_no`; `post_id` como
texto, exatamente como em `posts.csv`. Posts sem nenhuma relação não geram
linha.
