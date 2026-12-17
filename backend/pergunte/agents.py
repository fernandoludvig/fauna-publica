"""Agent registry: each Fauna Pública resident has its own dictionary, allowed tables, and prompts."""

from dataclasses import dataclass, field

from pergunte import prompts

TUCA_OUT_OF_SCOPE = (
    "Esse dado não está nesta base. Ela tem a execução da despesa do governo federal "
    "(empenhado, liquidado e pago) por órgão, função, programa, elemento de despesa, UF e emenda, de 2023 em diante."
)

TUCA_OUT_OF_SCOPE_EN = (
    "That data is not in this database. Tuca covers Brazilian federal budget execution "
    "(committed, liquidated, and paid amounts) by ministry/agency, function, program, expense item, state, and parliamentary amendment, from 2023 onward."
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

TUCA_EXAMPLES_EN = [
    {"categoria": "Top agencies", "pergunta": "Which 5 agencies spent the most in 2024?"},
    {"categoria": "Monthly trend", "pergunta": "How much did the Ministry of Health pay each month in 2025?"},
    {"categoria": "Annual total", "pergunta": "How much did the federal government pay in 2024?"},
    {"categoria": "Amendments by state", "pergunta": "Which 3 states received the most in parliamentary amendments in 2024?"},
    {"categoria": "IT spending", "pergunta": "How much was paid for IT services in 2024?"},
    {"categoria": "Education", "pergunta": "How much did the Ministry of Education pay each month in 2026?"},
    {"categoria": "Yearly series", "pergunta": "How much did the federal government pay each year?"},
    {"categoria": "Out of scope", "pergunta": "What is the Senate president's salary?"},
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
    exemplos_en: list[dict] = field(default_factory=list)
    generate_prompt: str = prompts.GENERATE
    answer_prompt: str = prompts.ANSWER
    out_of_scope_text: str = TUCA_OUT_OF_SCOPE
    out_of_scope_text_en: str = TUCA_OUT_OF_SCOPE_EN


ONCA_OUT_OF_SCOPE = (
    "Esse dado não está nesta base. A Pinta consulta obras públicas federais (Obrasgov): "
    "situação, município, órgão, valor previsto, paralisações com justificativa, execução física e empenhos."
)

ONCA_OUT_OF_SCOPE_EN = (
    "That data is not in this database. Pinta queries Brazilian federal public works (Obrasgov): "
    "project status, municipality, agency, planned budget, stoppage history with reasons, physical progress, and commitments."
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

ONCA_EXAMPLES_EN = [
    {"categoria": "Paid on stalled works", "pergunta": "How much has been paid on stalled works by state?"},
    {"categoria": "Stalled works by state", "pergunta": "Which 10 states have the most stalled federal works?"},
    {"categoria": "Stoppage reasons", "pergunta": "What are the most common reasons for work stoppages?"},
    {"categoria": "Physical progress", "pergunta": "What is the average physical completion percentage of stalled works?"},
    {"categoria": "By agency", "pergunta": "What is the planned value of stalled works by agency?"},
    {"categoria": "By state", "pergunta": "How many federal works are stalled in Maranhão?"},
    {"categoria": "Largest stalled works", "pergunta": "What are the 10 largest stalled works by planned value?"},
    {"categoria": "Yearly history", "pergunta": "How many work stoppages were recorded per year?"},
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
        exemplos_en=TUCA_EXAMPLES_EN,
        generate_prompt=prompts.GENERATE,
        answer_prompt=prompts.ANSWER,
        out_of_scope_text=TUCA_OUT_OF_SCOPE,
        out_of_scope_text_en=TUCA_OUT_OF_SCOPE_EN,
    ),
    "onca": Agent(
        key="onca",
        nome="Onça",
        schema_file="schema_onca.md",
        tables=frozenset(
            {"obras", "obras_municipios", "paralisacoes", "motivos_obra", "execucao_fisica", "empenhos_obra", "pagamentos_obra", "pagamentos_por_obra", "empenhos_portal"}
        ),
        classify_prompt=prompts.CLASSIFY_ONCA,
        period_sql="SELECT max(atualizado_em) FROM obras_carga",
        exemplos=ONCA_EXAMPLES,
        exemplos_en=ONCA_EXAMPLES_EN,
        generate_prompt=prompts.GENERATE_ONCA,
        answer_prompt=prompts.ANSWER_ONCA,
        out_of_scope_text=ONCA_OUT_OF_SCOPE,
        out_of_scope_text_en=ONCA_OUT_OF_SCOPE_EN,
    ),
}
