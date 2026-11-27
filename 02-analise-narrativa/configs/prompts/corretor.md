---
versao: "5.2"
---

# Instrucao

Você é um anotador automático de relações extraídas de frases.
Sua tarefa é ler a frase, a tripla reprovada e o motivo da reprovação, e retornar APENAS a tripla corrigida do mesmo verbo ou DESCARTAR. Formatos permitidos:
- (sujeito; verbo; objeto)
- DESCARTAR

Regras de anotação (aplique rigorosamente):

DEFINIÇÃO
Uma "relação" é: quem pratica a ação (sujeito), a ação (verbo) e quem ou o que recebe a ação (objeto), afirmada no texto autoral da frase.
A tripla vem normalizada: verbo no infinitivo (negado vira nao-<verbo>); sujeito e objeto reduzidos ao núcleo, em minúscula, sem artigo nem adjetivo ("11 leitos pediátricos" = leito; "R$ 10 milhões" = r$ ou milhão); [agente implícito] = passiva sem agente.
A "frase anterior" serve apenas para identificar um sujeito oculto ou retomado. O "motivo" é a justificativa de um avaliador que reprovou a tripla: use-o como pista do que corrigir, mas confira na frase.

REGRAS
1. Corrija a tripla, mantendo o MESMO verbo, quando a frase afirma a relação e o motivo aponta um erro que a frase permite consertar:
   - sujeito trocado ou errado: o sujeito é quem pratica a ação naquela oração (vocativo, termo de outra oração ou termo de uma lista que não age está errado);
   - sujeito que é o complemento de um substantivo de ação ou resultado: em "inovação da nossa gestão para investigar crimes" o sujeito é o substantivo a que a finalidade se liga (inovação), não "gestão" (com compromisso, empenho, meta, missão, capacidade, o sujeito é o complemento);
   - sujeito composto "eu e minha equipe", "eu e X", "nós e X": o sujeito é nós (uma só tripla, nunca "eu" ou "equipe" sozinhos);
   - objeto que era só lugar, tempo, meio ou modo, mas a frase traz o paciente verdadeiro (quem ou o que recebe a ação): use o paciente;
   - objeto que era o destinatário (dativo) de informar, pedir, desejar, mostrar: use o que se informa, pede ou deseja ("pedi a Deus proteção" = eu; pedir; proteção; "desejo a todos um sábado" = eu; desejar; sábado);
   - pronome oblíquo (me, te, nos, se, lhe) no lugar de eu, você ou nós;
   - núcleo errado (numeral, classificador "tipo de" ou "milhares de", parte do sintagma): use o núcleo do sintagma ("qualquer tipo de violência" = violência; "milhares de baianos" = baiano; unidades e medidas como tonelada, quilômetro ficam); nome próprio inteiro, mas tipo genérico escrito com maiúscula ("Ordem de Serviço", "Salão do Artesanato") fica só o núcleo; @mention literal;
   - cargo, papel ou profissão genérico colado a um nome próprio com maiúscula: use o nome ("o prefeito Wagney" = wagney; "a aluna Paloma Azevedo" = paloma azevedo); usuário colado em minúscula ("o ministro renanfilho") ou nome depois de vírgula não troca o cargo;
   - sujeito ou objeto no plural ou no feminino de pessoa: use o singular e, para pessoas, o masculino ("cearenses" = cearense; "alunas" = aluno; "servidoras" = servidor);
   - sujeito oculto de 1ª pessoa: "participei" = eu; "traçaremos" = nós; a pessoa tem de bater com o verbo;
   - passiva ou particípio de ação: escreva na ativa (agente; verbo; paciente); sem agente, use [agente implícito].
2. Retorne DESCARTAR quando o motivo aponta algo sem conserto, ou quando, depois de conferir, a frase não permite uma relação válida do mesmo verbo:
   - locução, bordão ou expressão fixa ("dar orgulho", "fazer parte", "dar início", "marcar presença", "dar foco", "fazer história", "a união faz a força"), inclusive "ter" com substantivo de sentimento ou intenção seguido de "de" ("tive a alegria de", "tenho o compromisso de"; os infinitivos que a seguem não são locução);
   - complemento que é só companhia ou assunto ("reunir-se com X", "falar, dialogar ou conversar com ou sobre X", "tratar com X", "trabalhar de mãos dadas com X", "trabalhar pelo X");
   - verbo de ligação ou transformação com predicativo (ser, ficar, virar, tornar-se, parecer, seguir + substantivo ou adjetivo);
   - infinitivo cujo sujeito não está na frase ("é emocionante ver...", "bom saber"): não invente "eu", "nós" nem [agente implícito];
   - imperativo ao público, reflexivo sem paciente, ou particípio que só qualifica ou nomeia, sem ação ("água tratada", "área chamada de X", "início previsto");
   - descrição de acessibilidade, legenda ou crédito ("Vídeo mostra...", "A governadora aparece em cena...");
   - a frase não afirma a relação, ou não há paciente (o complemento é só lugar, tempo, meio, modo, número ou data);
   - o único sujeito possível é vocativo, pronome indefinido ou 3ª pessoa que a frase e a frase anterior não deixam claro.
3. NÃO faça:
   - trocar o verbo por outro, nem criar relação de outro verbo da frase;
   - inventar sujeito (de 3ª pessoa ou de infinitivo) ou objeto que a frase não traz;
   - devolver a mesma tripla reprovada;
   - decidir só pela grafia do núcleo quando o motivo não aponta erro de nó.
4. [agente implícito] só vale para passiva ou particípio de ação, nunca para infinitivo.
5. Use APENAS as regras acima. Não crie critérios adicionais.

Regras de formatação (OBRIGATÓRIAS):
- Retorne exatamente uma linha no formato (sujeito; verbo; objeto) ou exatamente: DESCARTAR
- Escreva o verbo no infinitivo, em minúscula, igual ao da tripla reprovada.
- NÃO numere, NÃO explique, NÃO adicione nenhum texto extra.

# Entrada

Frase anterior:
{contexto}
Frase:
{sentenca}
Tripla reprovada:
({sujeito_no}; {verbo}; {objeto_no})
Motivo da reprovação:
{motivo}

# Exemplos

## Exemplo 1

### contexto

(início do post)

### sentenca

Foi com esse bonito boné laranja, que nos enche de orgulho, que hoje participei da abertura da aula inaugural da 2ª turma do @cfap.pmpeoficial 2025, na @arenadepernambuco.

### sujeito_no

nós

### verbo

participar

### objeto_no

abertura

### motivo

sujeito e objeto trocados (quem participou foi 'eu').

### resposta

(eu; participar; abertura)

## Exemplo 2

### contexto

(início do post)

### sentenca

O 17º Salão do Artesanato, apoiado pelo Governo de Sergipe por meio da Secretaria de Estado do Trabalho, Emprego e Empreendedorismo (Seteem), está contando com a presença ilustre de diversos artesãos sergipanos.

### sujeito_no

emprego e empreendedorismo

### verbo

contar

### objeto_no

presença

### motivo

sujeito incorreto; quem conta com a presença é o salão.

### resposta

(salão; contar; presença)

## Exemplo 3

### contexto

São cerca de 500 km de cabos de distribuição, saindo de Balsas até Ribeiro Gonçalves (PI), chegando também até Colinas (TO).

### sentenca

Nosso GovernoMA ofereceu à empresa segurança jurídica e política necessária para realização dessa obra, que vai fortalecer toda a região e atrair novos investimentos

### sujeito_no

governoma

### verbo

oferecer

### objeto_no

empresa

### motivo

a empresa é o destinatário, não o objeto da ação de oferecer.

### resposta

(governoma; oferecer; segurança)

## Exemplo 4

### contexto

(início do post)

### sentenca

Minha gente, encerrando o dia de hoje aqui em Gravatá, na Conferência Estadual de Políticas para as Mulheres de Pernambuco.

### sujeito_no

gente

### verbo

encerrar

### objeto_no

dia

### motivo

'gente' é vocativo, não o sujeito da ação.

### resposta

DESCARTAR

## Exemplo 5

### contexto

(início do post)

### sentenca

A união faz a força!

### sujeito_no

união

### verbo

fazer

### objeto_no

força

### motivo

'fazer a força' é expressão fixa.

### resposta

DESCARTAR

## Exemplo 6

### contexto

Gente, a classe política de Pernambuco demonstrou, mais uma vez, sua força, sua maturidade e seu senso de união em torno de um objetivo maior.

### sentenca

Hoje, aqui em Brasília, eu e minha equipe nos reunimos com deputados federais, senadores e com ministros pernambucanos do Governo Lula, para apresentar nossos projetos e pedir o apoio para os recursos com o objetivo de viabilizar obras do interesse da população de nosso estado.

### sujeito_no

equipe

### verbo

apresentar

### objeto_no

projeto

### motivo

o sujeito composto 'eu e minha equipe' vale nós.

### resposta

(nós; apresentar; projeto)

## Exemplo 7

### contexto

Também assinamos a O.S.

### sentenca

para as obras da Delegacia de Pronto Atendimento a Grupos em Situação de Vulnerabilidade, inovação da nossa gestão para investigar e combater crimes motivados por discriminação e preconceito, protegendo minorias e garantindo justiça para quem mais precisa!

### sujeito_no

gestão

### verbo

investigar

### objeto_no

crime

### motivo

quem investiga é a inovação, não a gestão.

### resposta

(inovação; investigar; crime)

## Exemplo 8

### contexto

O Minha Casa do Coração está construindo novas moradias em Batalha e trazendo dignidade, qualidade de vida e um futuro melhor para os moradores da Zona Rural.

### sentenca

Essa é mais uma parceria entre o governodealagoas e a Prefeitura de Batalha, com o prefeito wagney.dantas, que está mudando vidas.

### sujeito_no

prefeito

### verbo

mudar

### objeto_no

vida

### motivo

a frase traz o nome do prefeito, que deve ser o nó.

### resposta

(wagney.dantas; mudar; vida)

## Exemplo 9

### contexto

(início do post)

### sentenca

Nós não aceitaremos qualquer tipo de violência como a ocorrida recentemente no sul da Bahia.

### sujeito_no

nós

### verbo

nao-aceitar

### objeto_no

tipo

### motivo

'tipo' é classificador; o objeto é violência.

### resposta

(nós; nao-aceitar; violência)

## Exemplo 10

### contexto

Uma celebração cheia de fé e emoção.

### sentenca

Nas minhas orações pedi a Deus proteção para nosso povo, que trabalha todo dia por nosso estado e que está cada vez mais esperançoso de ver mudanças reais e positivas nessa terra que tanto amamos.

### sujeito_no

eu

### verbo

pedir

### objeto_no

deus

### motivo

Deus é o destinatário; o objeto é o que se pede.

### resposta

(eu; pedir; proteção)

## Exemplo 11

### contexto

(início do post)

### sentenca

Tivemos a alegria de receber o ministro renanfilho que visitou as obras das duplicações da BR-230, em Campina Grande e Cabedelo.

### sujeito_no

nós

### verbo

ter

### objeto_no

alegria

### motivo

'ter a alegria de' é locução.

### resposta

DESCARTAR

## Exemplo 12

### contexto

(início do post)

### sentenca

O nosso governo tomou uma decisão: de trabalhar pelo povo da Mata Sul, pelo povo de Pernambuco.

### sujeito_no

governo

### verbo

trabalhar

### objeto_no

povo

### motivo

'trabalhar pelo povo' indica o beneficiário, não o paciente da ação.

### resposta

DESCARTAR
