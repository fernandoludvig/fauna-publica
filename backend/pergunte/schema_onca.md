# Tabelas de obras públicas federais (DuckDB)

Base de obras e projetos de investimento do governo federal. Fonte: API pública do Obrasgov
(`api-publica.obrasgov.gestao.gov.br`), atualizada diariamente. Os nomes vêm como cadastrados
no sistema de origem (com acentos; muitos em MAIÚSCULAS).

## Tabela `obras` (uma linha por obra)

- `id` VARCHAR — identificador único da obra no Obrasgov (ex.: "151020.43-16").
- `nome` VARCHAR — nome da obra (ex.: "Construção de Ginásio", "Escola 6 Salas").
- `situacao` VARCHAR — situação atual: `'Cadastrada'`, `'Concluída'`, `'Em execução'`, `'Cancelada'`, `'Paralisada'`.
- `uf` VARCHAR — sigla da UF principal da obra ("SC", "MA", "PE").
- `orgao` VARCHAR — órgão responsável (`organizacao_resp`, ex.: "FUNDO NACIONAL DE DESENVOLVIMENTO DA EDUCAÇÃO", "MINISTERIO DA SAUDE").
- `natureza` VARCHAR — natureza da intervenção (ex.: "Obra", "Estudo", "Projeto").
- `especie` VARCHAR — espécie (ex.: "Construção", "Reforma", "Ampliação").
- `eixo` VARCHAR — eixo temático informado no cadastro (veja Armadilha 1: pouco confiável no FNDE).
- `tipo` VARCHAR — tipo informado no cadastro (veja Armadilha 1).
- `subtipo` VARCHAR — subtipo informado no cadastro (veja Armadilha 1).
- `dt_inicio_prevista` DATE — data prevista de início.
- `dt_fim_prevista` DATE — data prevista de conclusão.
- `dt_inicio_efetiva` DATE — data efetiva de início (pode ser NULL).
- `dt_fim_efetiva` DATE — data efetiva de conclusão (pode ser NULL).
- `valor_previsto` DECIMAL(18,2) — soma dos investimentos previstos para a obra (R$).
- `populacao_beneficiada` BIGINT — população estimada beneficiada (muitas obras têm NULL).
- `latitude` DOUBLE — latitude do primeiro ponto geográfico da obra.
- `longitude` DOUBLE — longitude do primeiro ponto geográfico da obra.
- `sistema_origem` VARCHAR — sistema de origem do cadastro (ex.: "Transferegov.br", "SIMEC-FNDE").

## Tabela `obras_municipios` (uma obra pode ter vários municípios)

- `id_obra` VARCHAR — chave para `obras.id`.
- `uf` VARCHAR — sigla da UF do município.
- `municipio` VARCHAR — nome do município (com acentos, ex.: "Alto Parnaíba", "Floresta").
- `cod_ibge` VARCHAR — código IBGE do município.

## Tabela `paralisacoes` (histórico de paralisações e cancelamentos)

- `id_obra` VARCHAR — chave para `obras.id`.
- `data` DATE — data do registro no histórico.
- `situacao` VARCHAR — situação registrada no histórico (ex.: `'Paralisada'`, `'Cancelada'`).
- `justificativa` VARCHAR — texto livre explicando o motivo da paralisação ou cancelamento.
- `tratativas` VARCHAR — se há tratativas em andamento ("Sim", "Não" ou vazio).
- `fase_tratativas` VARCHAR — fase das tratativas, quando informada.

## Tabela `motivos_obra` (por que cada obra parou — uma linha por obra paralisada)

- `id_obra` VARCHAR — mesma chave de `obras.id`.
- `data_paralisacao` DATE — data da paralisação mais recente.
- `justificativa` VARCHAR — o texto original dessa paralisação.
- `motivo_informado` BOOLEAN — `true` quando o texto explica um motivo de verdade; `false` quando é só "Paralisada", nota de sistema, anexo ou não existe.
- `categoria` VARCHAR — motivo agrupado: `empresa_contratada` (abandono, rescisão, falência, desistência da contratada), `recursos` (falta de recurso ou de repasse), `tecnico_projeto` (problema técnico ou de projeto), `contrato_prazo` (contrato ou convênio vencido, prazo, trâmites), `licitacao` (licitação deserta, fracassada, nova licitação), `clima` (chuvas, enchentes), `juridico_controle` (decisão judicial, parecer jurídico, órgão de controle), `terreno_licenca` (terreno, desapropriação, licença), `outro`, ou `nao_informado` quando `motivo_informado = false`.

Para "por que as obras pararam" ou "principais motivos", agrupe por `categoria` usando **esta** tabela (não `paralisacoes.justificativa`, que é texto livre e na maioria das obras diz só "Paralisada"). **Regra de cobertura obrigatória:** devolva também quantas obras do recorte têm `motivo_informado = true` e quantas existem no total, e a resposta deve dizer "motivo informado para X de Y obras". Não trate `nao_informado` como motivo no ranking; informe-o à parte. Para citar exemplos de motivo, use `justificativa` das linhas com `motivo_informado = true`.

## Tabela `execucao_fisica` (registro mais recente por obra)

- `id_obra` VARCHAR — chave para `obras.id` (no máximo uma linha por obra).
- `percentual` DOUBLE — percentual de execução física (0 a 100).
- `dt_atualizacao` DATE — data da última atualização do percentual.

## Tabela `empenhos_obra` (empenhos ligados à obra no Obrasgov)

- `id_obra` VARCHAR — chave para `obras.id`.
- `ug` VARCHAR — código da Unidade Gestora emitente (6 dígitos, texto).
- `numero` VARCHAR — número do empenho (ex.: "2024NE000668").
- `natureza` VARCHAR — código da natureza da despesa (ex.: "449051").
- `valor_empenhado` DECIMAL(18,2) — valor empenhado (R$).
- `cod_autor_emenda` VARCHAR — código do autor da emenda parlamentar ("0" ou vazio quando não há emenda).
- `data_emissao` DATE — data de emissão do empenho (pode ser NULL).

## Tabela `pagamentos_obra` (pagamentos de cada empenho das obras, da API do Portal da Transparência)

Pagamentos efetivos de cada empenho de `empenhos_obra`, consultados um a um na API do Portal da Transparência
(CGU): para cada pagamento, o valor que foi para aquele empenho. Inclui todos os anos que o Portal registra.

- `ug` VARCHAR — código da Unidade Gestora (6 dígitos), liga com `empenhos_obra.ug`.
- `numero` VARCHAR — número do empenho, liga com `empenhos_obra.numero`.
- `data_pagamento` DATE — data do pagamento no Portal da Transparência.
- `codigo_pagamento` VARCHAR — identificador do documento de pagamento.
- `valor_pago` DECIMAL(18,2) — valor pago no exercício (R$).
- `rp_pagos` DECIMAL(18,2) — valor de restos a pagar pagos (R$). Para total efetivamente pago, some `valor_pago + rp_pagos`.

## Tabela `pagamentos_por_obra` (pagamentos já somados por obra)

Uma linha por obra que tem pelo menos um pagamento encontrado; obra sem linha aqui = sem pagamento encontrado.

- `id_obra` VARCHAR — chave para `obras.id`.
- `total_pago` DECIMAL — soma de `valor_pago + rp_pagos` de todos os pagamentos dos empenhos da obra (R$).
- `n_pagamentos` BIGINT — quantidade de pagamentos.
- `primeiro_pagamento`, `ultimo_pagamento` DATE — datas do primeiro e do último pagamento.

## Tabela `empenhos_portal` (quais empenhos foram encontrados no Portal)

- `ug`, `numero` VARCHAR — mesma chave de `empenhos_obra`.
- `encontrado` BOOLEAN — `false` quando o Portal não reconheceu o empenho (o Obrasgov não informa a gestão; foram tentadas a 00001 e as gestões que a UG usa na execução da despesa). Empenho não encontrado não quer dizer "sem pagamento": diga que o pagamento não pôde ser verificado.
- `gestao` VARCHAR — a gestão com que o empenho foi encontrado.
- `consultado_em` TIMESTAMP — quando a consulta foi feita.

## Armadilhas

1. **`eixo`, `tipo` e `subtipo` vêm errados em grande parte das obras do FNDE:** escolas aparecem marcadas como "Infraestrutura Hídrica, Portos, Hidrovia / Dragagem". Para classificar área ou setor (educação, saúde, esporte, transporte), filtre por `orgao` e `nome`, nunca confie apenas em `eixo`/`tipo`/`subtipo`.
2. **"Paralisada agora" é diferente de "já foi paralisada":**
   - Paralisada atualmente: `obras.situacao = 'Paralisada'`.
   - Já teve paralisação no histórico: estar presente em `paralisacoes` (mesmo que hoje esteja concluída ou em execução).
3. **`valor_previsto`, `valor_empenhado` e valor pago (`valor_pago + rp_pagos`) são conceitos diferentes — nunca some um com o outro.** `valor_previsto` é estimativa cadastral; `valor_empenhado` é recurso reservado nos empenhos ligados; pago é o dinheiro efetivamente desembolsado em `pagamentos_obra`.
4. **Regra obrigatória de cobertura em toda consulta de pagamento:** nem toda obra tem empenho ligado no Obrasgov, nem todo empenho é encontrado no Portal (ver `empenhos_portal`). Por isso, toda consulta de valor pago parte de `obras` com `LEFT JOIN` e retorna obrigatoriamente as colunas de cobertura e o período:
   - `count(pp.id_obra) AS obras_com_pagamento` e `count(*) AS total_obras` (com `pagamentos_por_obra pp`);
   - `min(pp.primeiro_pagamento)` / `max(pp.ultimo_pagamento)`.
4b. **Total pago por obra, UF, órgão, município ou motivo: use `pagamentos_por_obra`, nunca `pagamentos_obra`.** Ela tem uma linha por obra, então `obras o LEFT JOIN pagamentos_por_obra pp ON pp.id_obra = o.id` nunca duplica. Juntar `pagamentos_obra` e `empenhos_obra` mais de uma vez na mesma consulta multiplica os valores. `pagamentos_obra` só serve para recortes pela data de cada pagamento (por ano, por mês, antes/depois de uma data).
5. **Uma obra pode aparecer em vários municípios em `obras_municipios`** (ex.: rodovias, adutoras) e pode ter vários registros em `paralisacoes`, `empenhos_obra` ou `pagamentos_obra`. Ao fazer `JOIN` com essas tabelas, nunca some `obras.valor_previsto` diretamente sem deduplicar por `obras.id` (use `COUNT(DISTINCT o.id)` ou agregue primeiro em uma CTE com `SELECT DISTINCT id, valor_previsto`).
6. **Filtre texto sem depender de acento nem de caixa:** `strip_accents(lower(coluna)) LIKE '%...%'`, com o trecho entre aspas também em minúsculas e sem acento (`'%educacao%'`, nunca `'%Educação%'`). Para `uf`, use sigla maiúscula (`'MA'`, `'SC'`).
7. **Nem toda obra tem empenho ligado em `empenhos_obra` nem registro em `execucao_fisica`.** Use `LEFT JOIN` quando quiser contar ou listar obras mesmo sem execução física, empenho ou pagamento.
8. **Neutralidade:** descreva os dados (quantidade, órgão, município, justificativa registrada, valores). Nunca acuse irregularidade, desvio ou dê adjetivos sobre gestores, partidos ou parlamentares.
9. Para rankings, use `ORDER BY ... DESC LIMIT n`; se a pergunta não disser n, use 10.
