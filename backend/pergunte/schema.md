# Tabela `despesas` (DuckDB)

Execução da despesa do governo federal, uma linha por combinação de unidade,
classificação orçamentária, localização e emenda **em cada mês**. Fonte: Portal da
Transparência (CGU), arquivos "Despesas — execução". Os nomes vêm como no original
(com acentos; alguns em MAIÚSCULAS).

## Colunas

Tempo
- `mes` DATE — primeiro dia do mês do lançamento (2024-11-01 = novembro de 2024).

Quem gastou (hierarquia administrativa)
- `cod_orgao_superior`, `orgao_superior` — ministério ou equivalente. Ex.: "Ministério da Saúde", "Ministério da Educação", "Ministério da Defesa".
- `cod_orgao_subordinado`, `orgao_subordinado` — órgão vinculado. Ex.: "Ministério da Defesa - Unidades com vínculo direto", universidades, institutos.
- `cod_unidade_gestora`, `unidade_gestora` — unidade que executou (MAIÚSCULAS). Ex.: "HOSPITAL DAS FORCAS ARMADAS".
- `cod_gestao`, `gestao` — ex.: "TESOURO NACIONAL".
- `cod_unidade_orcamentaria`, `unidade_orcamentaria`.

Para quê (classificação funcional e programática)
- `cod_funcao`, `funcao` — área de governo. Ex.: "Saúde", "Educação", "Defesa nacional", "Administração", "Agricultura".
- `cod_subfuncao`, `subfuncao` — ex.: "Administração geral", "Tecnologia da informação".
- `cod_programa`, `programa` — programa orçamentário (MAIÚSCULAS).
- `cod_acao`, `acao` — ação orçamentária (MAIÚSCULAS).
- `cod_plano_orcamentario`, `plano_orcamentario`.
- `cod_programa_governo`, `programa_governo` — quase sempre "Sem informação"; evite.

Onde
- `uf` — sigla do estado ("SC", "SP"). **Vazio** na maioria das despesas de abrangência nacional.
- `municipio` — MAIÚSCULAS ("BRASÍLIA", "PORTO ALEGRE"). Vazio na maioria das linhas.
- `cod_subtitulo`, `subtitulo`, `cod_localizador`, `localizador`, `sigla_localizador`, `desc_localizador` — localizador do gasto ("NACIONAL", nome de estado ou município); `desc_localizador` costuma ser "Sem informação".

Emenda parlamentar
- `cod_autor_emenda`, `autor_emenda` — no formato "NOME / EMENDA N" (ex.: "BANCADA DE RONDONIA / EMENDA 8"). "SEM EMENDA" quando não há emenda; "Informação do autor não disponível" quando não se sabe o autor.

Natureza do gasto
- `cod_categoria_economica`, `categoria_economica` — "DESPESAS CORRENTES" ou "DESPESAS DE CAPITAL".
- `cod_grupo_despesa`, `grupo_despesa` — "Pessoal e Encargos Sociais", "Outras Despesas Correntes", "Investimentos", "Inversões Financeiras", "Juros e Encargos da Dívida", "Amortização/Refinanciamento da Dívida".
- `cod_elemento_despesa`, `elemento_despesa` — ex.: "Material de Consumo", "Serviços de Tecnologia da Informação e Com" (cortado assim no original).
- `cod_modalidade`, `modalidade` — ex.: "Aplicações Diretas", "Transferências a Municípios - Fundo a Fundo".

Valores (R$, DECIMAL)
- `valor_empenhado` — reservado para a despesa.
- `valor_liquidado` — serviço ou bem entregue e conferido.
- `valor_pago` — dinheiro efetivamente pago.
- `rp_inscritos`, `rp_cancelados`, `rp_pagos` — restos a pagar (despesas de anos anteriores) inscritos, cancelados e pagos no mês.

## Armadilhas

1. **Os valores são o movimento do mês, não saldo acumulado.** Para um ano, some os meses (`SUM(...)` com `WHERE mes BETWEEN ...`). Nunca pegue o valor de um único mês como total do ano.
2. **Valores negativos são estornos e entram na soma.** Não filtre `> 0`.
3. **Empenhado, liquidado e pago são fases diferentes; não some uma com a outra.** No mesmo mês o pago pode superar o empenhado, porque paga despesas empenhadas antes. Quando a pergunta disser "gasto", "gastou", "despesa" ou "pagou", use `valor_pago`. Use `valor_empenhado` ou `valor_liquidado` só quando a pergunta pedir essa fase.
4. **`uf` e `municipio` vazios** significam despesa nacional ou sem localização, não "zero". Para perguntas por estado, diga que despesas nacionais sem UF ficam de fora.
5. "Sem informação", "SEM EMENDA" e "Informação do autor não disponível" são **valores literais** da coluna.
6. **Filtre nomes sem depender de acento nem de caixa:** `strip_accents(lower(orgao_superior)) LIKE '%saude%'`. Isso vale para qualquer coluna de texto.
7. **Pergunta sem período:** use todo o período carregado e devolva também `min(mes)` e `max(mes)` no resultado para a resposta dizer o intervalo.
8. **Nomes de órgão e de elemento de despesa vêm cortados em cerca de 45 caracteres** no arquivo original ("Ministério do Desenvolvimento e Assistência", "Serviços de Tecnologia da Informação e Com"). Filtre por um trecho com `LIKE`, nunca por igualdade com o nome completo.
9. Para rankings, use `ORDER BY ... DESC LIMIT n`; se a pergunta não disser n, use 10.
