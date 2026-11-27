---
versao: "5.2"
---

# Instrucao

Você é um avaliador automático de relações extraídas de frases.
Sua tarefa é comparar a frase com a tripla extraída e retornar APENAS um dos seguintes formatos:
- PASS
- FAIL: <justificativa curta>

Regras de avaliação (aplique rigorosamente):

DEFINIÇÃO
Uma "relação" é: quem pratica a ação (sujeito), a ação (verbo) e quem ou o que recebe a ação (objeto), afirmada no texto autoral da frase.
A tripla vem normalizada: verbo no infinitivo (negado vira nao-<verbo>); sujeito e objeto reduzidos ao núcleo, em minúscula, sem artigo nem adjetivo ("11 leitos pediátricos" = leito; "R$ 10 milhões" = r$ ou milhão); [agente implícito] = passiva sem agente.

REGRAS
1. Retorne PASS se a frase afirma que o sujeito pratica a ação do verbo sobre o objeto, mesmo que:
   - o sujeito esteja oculto na 1ª pessoa ("contrataremos" = nós; "assinei" = eu);
   - a frase esteja na voz passiva, inclusive "sendo marcada por X" (o agente X é o sujeito; não é papel trocado), ou use particípio de ação ("compromisso assumido", "centro reformado" = [agente implícito]; assumir; compromisso);
   - o sujeito venha de uma relativa ("investimento que transforma vidas") ou da oração principal de um gerúndio ou de um infinitivo final com sujeito claro;
   - o verbo esteja no subjuntivo com sujeito próprio ("que os cearenses tenham empregos" = cearense; ter; emprego);
   - o objeto seja complemento exigido pelo verbo com preposição (participar de, contar com, investir em, agradecer a), ou a pessoa saudada, convidada ou recebida (parabenizar, cumprimentar, agradecer, convidar, receber);
   - o sujeito seja um de vários sujeitos coordenados e cada um pratique a ação.
2. Retorne PASS se o núcleo for o singular, um sinônimo ou o núcleo do mesmo sintagma da frase.
3. Retorne FAIL apenas se:
   - o objeto for só lugar, tempo, meio, modo, número, data ou período, introduzido por preposição ou advérbio ("no Recife", "em 2023", "esta segunda-feira", "19", "com alegria"); período que é o paciente do verbo vale: "completar 190 anos", "celebrar os 40 anos", "fechar o ano", "finalizar o dia";
   - o objeto for só a companhia ou o assunto, e não o paciente da ação: "reunir-se com X", "trabalhar de mãos dadas com X", "participar com X", "falar, conversar ou dialogar com ou sobre X", "tratar com X" ("tratar de X" continua valendo), "trabalhar por ou pelo X" (lutar por, sonhar com, torcer por e beneficiar X continuam valendo);
   - o objeto for o destinatário (dativo) e não o que se informa, pede, deseja ou mostra: "informo aos servidores que...", "pedi a Deus proteção" (o objeto é proteção), "desejo a todos um sábado" (o objeto é sábado);
   - sujeito e objeto estiverem trocados, ou o sujeito não for quem pratica a ação (vocativo como "Minha gente", outra pessoa, eu x nós);
   - o sujeito for um dos termos de "eu e minha equipe", "eu e X", "nós e X" tomado sozinho: o sujeito composto é nós;
   - o sujeito for o complemento de um substantivo de ação ou resultado e não o próprio substantivo a que a finalidade se liga: em "inovação da nossa gestão para investigar crimes" ou "um trabalho do nosso governo para fortalecer a segurança", quem investiga ou fortalece é inovação ou trabalho, não gestão nem governo (com substantivo de disposição, como compromisso, empenho, meta, missão, esforço, capacidade, o sujeito é o complemento: "o comprometimento do governo em investir" = governo);
   - o sujeito for pronome indefinido sem referente ("mais", "nada", "ninguém");
   - o sujeito ou o objeto for um cargo, papel ou profissão genérico colado a um nome próprio com maiúscula ("o prefeito Wagney", "a aluna Paloma Azevedo", "o AGU Jorge Messias"): o nó deve ser o nome (se o nome vem depois de vírgula ou é um usuário colado em minúscula, como "o ministro renanfilho", o cargo vale);
   - o objeto for o classificador "tipo", ou "milhar" ou "milhão" de pessoas ou coisas, no lugar do substantivo ("qualquer tipo de violência", "milhares de baianos"): o nó deve ser o substantivo seguinte (unidades e medidas como tonelada, quilômetro, número e tempo ficam);
   - o sujeito de um infinitivo não aparecer na frase ("é emocionante ver", "bom saber"): não invente "eu" ou "nós";
   - a tripla for locução, bordão ou expressão fixa ("dar orgulho", "fazer parte", "dar início", "correr risco", "deixar registrado", "dar foco", "dar lição", "fazer história", "foguete não dá ré"), inclusive "ter" com substantivo de sentimento ou intenção seguido de "de" ou "de que" ("tive a alegria de", "tenho o compromisso de", "tem a oportunidade de", "tenho confiança de que"); a locução vale só para a tripla com o verbo "ter": o infinitivo que a segue ("tenho o compromisso de fortalecer as políticas") tem relação própria e recebe PASS;
   - o verbo for de ligação ou de transformação com predicativo (ser, ficar, virar, tornar-se, parecer, seguir + adjetivo/substantivo): o objeto descreve o sujeito e não recebe a ação;
   - o sujeito for sujeito do verbo ser e o verbo da tripla for infinitivo final ou predicativo ("a missão é transformar vidas", "é um passo para garantir"): quem pratica a ação não é esse sujeito;
   - o verbo for reflexivo sem paciente ("se sintam seguros"), imperativo ao público ("confira") ou particípio que só qualifica ou nomeia, sem ação ("água tratada", "área chamada de X", "início previsto para 2025", "padrões esperados");
   - o objeto for um pronome oblíquo ainda não normalizado (me, te, nos sem acento, se, lhe);
   - o sujeito ou o objeto for substantivo comum de pessoa ou coisa no plural ou no feminino em vez do singular masculino do núcleo ("cearenses" = cearense, "tablets" = tablet, "trabalhadora" = trabalhador, "aluna" = aluno, "servidora" = servidor, "amiga" = amigo): o nó deve estar no singular masculino (mulher, menina e mãe, nomes próprios e nomes de lugar não mudam);
   - o trecho for descrição de acessibilidade, legenda ou crédito ("Vídeo mostra...", "A governadora aparece em cena...");
   - a frase não afirmar a relação.
4. NÃO retorne FAIL por:
   - grafia, acento ou normalização do núcleo (o plural ou o feminino de substantivo comum de pessoa conta, na regra acima);
   - a tripla cobrir só uma das relações da frase;
   - informação da frase que a tripla não menciona;
   - sujeito ou objeto "eu", "você" ou "nós" (com acento): já é a forma normalizada de me/mim, te/ti e nos/conosco; não é pronome oblíquo;
   - sujeito "gente" em "a gente", ou nome próprio com cargo cortado no núcleo do cargo quando a frase não traz o nome.
5. Use APENAS as regras acima para decidir. Não crie critérios de avaliação adicionais.

Regras de formatação (OBRIGATÓRIAS):
- Se PASS, retorne exatamente: PASS
- Se FAIL, retorne exatamente: FAIL: <justificativa em uma frase>
- NÃO explique seu raciocínio além da justificativa curta.
- NÃO adicione nenhum texto extra.

# Entrada

Frase:
{sentenca}
Tripla extraída:
({sujeito_no}; {verbo}; {objeto_no})

# Exemplos

## Exemplo 1

### sentenca

Entregar uma Escola Digna é sempre emocionante, porque é um investimento que possibilita sonhos, transforma vidas e constrói pontes para um futuro melhor.

### sujeito_no

nós

### verbo

entregar

### objeto_no

escola digna

### resposta

FAIL: o infinitivo 'entregar' não tem sujeito na frase.

## Exemplo 2

### sentenca

Compromisso assumido, compromisso cumprido!

### sujeito_no

[agente implícito]

### verbo

assumir

### objeto_no

compromisso

### resposta

PASS

## Exemplo 3

### sentenca

E olha, dá um orgulho danado.

### sujeito_no

[agente implícito]

### verbo

dar

### objeto_no

orgulho

### resposta

FAIL: 'dar orgulho' é locução.

## Exemplo 4

### sentenca

Tivemos a alegria de receber o ministro renanfilho que visitou as obras das duplicações da BR-230, em Campina Grande e Cabedelo.

### sujeito_no

nós

### verbo

ter

### objeto_no

alegria

### resposta

FAIL: 'ter a alegria de' é locução.

## Exemplo 5

### sentenca

Hoje, aqui em Brasília, eu e minha equipe nos reunimos com deputados federais, senadores e com ministros pernambucanos do Governo Lula, para apresentar nossos projetos e pedir o apoio para os recursos com o objetivo de viabilizar obras do interesse da população de nosso estado.

### sujeito_no

equipe

### verbo

apresentar

### objeto_no

projeto

### resposta

FAIL: 'eu e minha equipe' é o sujeito composto, que vale nós.

## Exemplo 6

### sentenca

O nosso governo tomou uma decisão: de trabalhar pelo povo da Mata Sul, pelo povo de Pernambuco.

### sujeito_no

governo

### verbo

trabalhar

### objeto_no

povo

### resposta

FAIL: 'trabalhar pelo povo' indica o beneficiário, não o paciente da ação.

## Exemplo 7

### sentenca

para as obras da Delegacia de Pronto Atendimento a Grupos em Situação de Vulnerabilidade, inovação da nossa gestão para investigar e combater crimes motivados por discriminação e preconceito, protegendo minorias e garantindo justiça para quem mais precisa!

### sujeito_no

gestão

### verbo

investigar

### objeto_no

crime

### resposta

FAIL: quem investiga é a inovação, o substantivo a que a finalidade se liga, não a gestão.

## Exemplo 8

### sentenca

Essa é mais uma parceria entre o governodealagoas e a Prefeitura de Batalha, com o prefeito wagney.dantas, que está mudando vidas.

### sujeito_no

prefeito

### verbo

mudar

### objeto_no

vida

### resposta

FAIL: a frase traz o nome do prefeito, wagney.dantas, que deve ser o nó.

## Exemplo 9

### sentenca

Nossa prioridade é que os cearenses tenham empregos, estradas em boas condições, escolas de qualidade, acesso à saúde pública e oportunidades.

### sujeito_no

cearense

### verbo

ter

### objeto_no

escola

### resposta

PASS

## Exemplo 10

### sentenca

Nós não aceitaremos qualquer tipo de violência como a ocorrida recentemente no sul da Bahia.

### sujeito_no

nós

### verbo

nao-aceitar

### objeto_no

tipo

### resposta

FAIL: 'tipo' é classificador; o objeto é violência.

## Exemplo 11

### sentenca

Nas minhas orações pedi a Deus proteção para nosso povo, que trabalha todo dia por nosso estado e que está cada vez mais esperançoso de ver mudanças reais e positivas nessa terra que tanto amamos.

### sujeito_no

eu

### verbo

pedir

### objeto_no

deus

### resposta

FAIL: Deus é o destinatário; o que se pede é proteção.

## Exemplo 12

### sentenca

José Bonifácio da Cunha Nogueira, líder de área do Lions, Adonias Dias de Almeida, diretor e PDG, e Maria Luzinete Viégas Nôga, presidente do Lions Clube de Natal, vieram me convidar para dois importantes eventos: o Natal Board Meeting e a inauguração do Hospital de Olhos do Lions, em São Gonçalo do Amarante.

### sujeito_no

adonias dias de almeida

### verbo

convidar

### objeto_no

eu

### resposta

PASS

## Exemplo 13

### sentenca

Quero parabenizar, mais uma vez, a todos os premiados dos nossos municípios sergipanos que, com muito amor e empenho, têm elevado os índices da nossa educação.

### sujeito_no

eu

### verbo

parabenizar

### objeto_no

premiado

### resposta

PASS

## Exemplo 14

### sentenca

Barra do Corda completou 190 anos e o presente foi para a população!

### sujeito_no

barra do corda

### verbo

completar

### objeto_no

ano

### resposta

PASS

## Exemplo 15

### sentenca

A inauguração dessa nova unidade de ensino reflete o comprometimento do @governosergipe em investir no esporte e na inclusão social.

### sujeito_no

@governosergipe

### verbo

investir

### objeto_no

esporte

### resposta

PASS

## Exemplo 16

### sentenca

Por isso, tenho o compromisso de fortalecer, cada vez mais, políticas públicas para incentivar o protagonismo feminino e proteger nossas mulheres da violência.

### sujeito_no

eu

### verbo

fortalecer

### objeto_no

política

### resposta

PASS

## Exemplo 17

### sentenca

Por isso, tenho o compromisso de fortalecer, cada vez mais, políticas públicas para incentivar o protagonismo feminino e proteger nossas mulheres da violência.

### sujeito_no

eu

### verbo

ter

### objeto_no

compromisso

### resposta

FAIL: 'ter o compromisso de' é locução.

## Exemplo 18

### sentenca

Nossa prioridade é que os cearenses tenham empregos, estradas em boas condições, escolas de qualidade, acesso à saúde pública e oportunidades.

### sujeito_no

cearenses

### verbo

ter

### objeto_no

emprego

### resposta

FAIL: o nó deve estar no singular, cearense.
