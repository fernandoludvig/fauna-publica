"""Agent registry: each Fauna Pública resident has its own dictionary, allowed tables, and prompts."""

from dataclasses import dataclass

from pergunte import prompts

TUCA_OUT_OF_SCOPE = (
    "Esse dado não está nesta base. Ela tem a execução da despesa do governo federal "
    "(empenhado, liquidado e pago) por órgão, função, programa, elemento de despesa, UF e emenda, de 2023 em diante."
)

TUCA_EXAMPLES = [
    {"categoria": "Ranking de órgãos", "pergunta": "Quais os 5 órgãos que mais pagaram em 2024?"},
    {"categoria": "Evolução mensal", "pergunta": "Quanto o Ministério da Saúde pagou em cada mês de 2025?"},
    {"categoria": "Total geral", "pergunta": "Quanto o governo federal pagou em 2024?"},
    {"categoria": "Emendas por estado", "pergunta": "Quais as 3 UFs com maior valor pago em emendas parlamentares em 2024?"},
    {"categoria": "Tecnologia da informação", "pergunta": "Quanto foi pago com serviços de tecnologia da informação em 2024?"},
    {"categoria": "Educação", "pergunta": "Quanto o Ministério da Educação pagou em cada mês de 2026?"},
    {"categoria": "Série anual", "pergunta": "Quanto o governo federal pagou em cada ano?"},
    {"categoria": "Fora do escopo", "pergunta": "Qual o salário do presidente do Senado?"},
]


@dataclass(frozen=True)
class Agent:
    key: str
    nome: str
    schema_file: str
    tables: frozenset[str]
    classify_prompt: str
    period_sql: str
    exemplos: list[dict]
    generate_prompt: str = prompts.GENERATE
    answer_prompt: str = prompts.ANSWER
    out_of_scope_text: str = TUCA_OUT_OF_SCOPE


ONCA_OUT_OF_SCOPE = (
    "Esse dado não está nesta base. A Onça consulta obras públicas federais (Obrasgov) e "
    "pagamentos ligados a empenhos de obras na CGU (jan/2023–nov/2026): situação, município, órgão, "
    "valor previsto, paralisações com justificativa, execução física, empenhos e pagamentos."
)

ONCA_EXAMPLES = [
    {"categoria": "Pago em obras paradas", "pergunta": "Quanto já foi pago em obras paralisadas por estado?"},
    {"categoria": "Obras paradas por estado", "pergunta": "Quais os 10 estados com mais obras paralisadas?"},
    {"categoria": "Motivos de paralisação", "pergunta": "Quais as justificativas mais comuns de paralisação?"},
    {"categoria": "Execução física", "pergunta": "Qual o percentual médio de execução física das obras paralisadas?"},
    {"categoria": "Por órgão", "pergunta": "Qual o valor previsto das obras paralisadas por órgão?"},
    {"categoria": "Por estado", "pergunta": "Quantas obras estão paralisadas no Maranhão?"},
    {"categoria": "Maiores obras", "pergunta": "Quais as 10 maiores obras paralisadas por valor previsto?"},
    {"categoria": "Histórico anual", "pergunta": "Quantas paralisações foram registradas por ano?"},
]


AGENTS: dict[str, Agent] = {
    "tuca": Agent(
        key="tuca",
        nome="Tuca",
        schema_file="schema.md",
        tables=frozenset({"despesas"}),
        classify_prompt=prompts.CLASSIFY,
        period_sql="SELECT min(mes), max(mes) FROM despesas",
        exemplos=TUCA_EXAMPLES,
        generate_prompt=prompts.GENERATE,
        answer_prompt=prompts.ANSWER,
        out_of_scope_text=TUCA_OUT_OF_SCOPE,
    ),
    "onca": Agent(
        key="onca",
        nome="Onça",
        schema_file="schema_onca.md",
        tables=frozenset(
            {"obras", "obras_municipios", "paralisacoes", "execucao_fisica", "empenhos_obra", "pagamentos_obra"}
        ),
        classify_prompt=prompts.CLASSIFY_ONCA,
        period_sql="SELECT max(atualizado_em) FROM obras_carga",
        exemplos=ONCA_EXAMPLES,
        generate_prompt=prompts.GENERATE_ONCA,
        answer_prompt=prompts.ANSWER_ONCA,
        out_of_scope_text=ONCA_OUT_OF_SCOPE,
    ),
}
