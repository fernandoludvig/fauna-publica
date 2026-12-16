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

## Armadilhas

1. **`eixo`, `tipo` e `subtipo` vêm errados em grande parte das obras do FNDE:** escolas aparecem marcadas como "Infraestrutura Hídrica, Portos, Hidrovia / Dragagem". Para classificar área ou setor (educação, saúde, esporte, transporte), filtre por `orgao` e `nome`, nunca confie apenas em `eixo`/`tipo`/`subtipo`.
2. **"Paralisada agora" é diferente de "já foi paralisada":**
   - Paralisada atualmente: `obras.situacao = 'Paralisada'`.
   - Já teve paralisação no histórico: estar presente em `paralisacoes` (mesmo que hoje esteja concluída ou em execução).
3. **`valor_previsto`, `valor_empenhado` e valor pago são conceitos diferentes — nunca some um com o outro.** `valor_previsto` é estimativa cadastral; `valor_empenhado` é recurso reservado nos empenhos ligados. Quando não houver tabela de pagamentos carregada para responder sobre valores efetivamente pagos, não substitua `valor_previsto` ou `valor_empenhado` por "pago" — deixe claro que não há dados de pagamento nesta consulta.
4. **Uma obra pode aparecer em vários municípios em `obras_municipios`** (ex.: rodovias, adutoras) e pode ter vários registros em `paralisacoes` ou `empenhos_obra`. Ao fazer `JOIN` com essas tabelas, nunca some `obras.valor_previsto` diretamente sem deduplicar por `obras.id` (use `COUNT(DISTINCT o.id)` ou agregue primeiro em uma CTE com `SELECT DISTINCT id, valor_previsto`).
5. **Filtre texto sem depender de acento nem de caixa:** `strip_accents(lower(coluna)) LIKE '%...%'`, com o trecho entre aspas também em minúsculas e sem acento (`'%educacao%'`, nunca `'%Educação%'`). Para `uf`, use sigla maiúscula (`'MA'`, `'SC'`).
6. **Nem toda obra tem empenho ligado em `empenhos_obra` nem registro em `execucao_fisica`.** Use `LEFT JOIN` quando quiser contar ou listar obras mesmo sem execução física ou empenho.
7. **Neutralidade:** descreva os dados (quantidade, órgão, município, justificativa registrada, valores). Nunca acuse irregularidade, desvio ou dê adjetivos sobre gestores, partidos ou parlamentares.
8. Para rankings, use `ORDER BY ... DESC LIMIT n`; se a pergunta não disser n, use 10.
