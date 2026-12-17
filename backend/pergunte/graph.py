"""classify → generate → execute → (retry up to N) → respond.

The loop bound is the point of this module: every extra attempt costs a model
call, so the graph stops at `max_attempts` and says so instead of trying forever.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from pergunte import prompts, schema_prompt
from pergunte.agents import AGENTS, Agent
from pergunte.chart import Chart, choose_chart
from pergunte.llm import LLM
from pergunte.sqlguard import QueryResult, run_query

SAFETY_CEILING = 15  # used only when the cap is disabled for the loop experiment
EMPTY_FEEDBACK = (
    "resultado vazio. Confira acentos e grafia dos filtros de texto. Se a pergunta pede um mês fora do período "
    "carregado, o vazio está correto: repita a mesma consulta. Não remova nem afrouxe filtros só para ter linhas."
)
OUT_OF_SCOPE_TEXT = AGENTS["tuca"].out_of_scope_text


@dataclass
class AskResult:
    status: Literal["ok", "out_of_scope", "failed"]
    text: str
    sql: str | None
    attempts: int
    columns: list[str]
    rows: list[list]
    truncated: bool
    chart: Chart | None
    cost_usd: float
    answers_question: bool = True


class State(TypedDict, total=False):
    question: str
    idioma: str
    in_scope: bool
    sql: str | None
    previous: list[tuple[str, str]]
    attempts: int
    empty_retried: bool
    result: QueryResult | None
    text: str
    status: str
    cost: float
    answers: bool


def _json_value(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, date):
        return v.strftime("%Y-%m")
    return v


def _format_period_bound(v) -> str:
    if isinstance(v, date):
        return v.strftime("%Y-%m")
    return str(v)


def _loaded_period(db_path: Path, period_sql: str) -> str:
    from pergunte.sqlguard import connect_read_only

    con = connect_read_only(db_path)
    try:
        row = con.execute(period_sql).fetchone()
    finally:
        con.close()
    if not row or row[0] is None:
        return "sem data registrada"
    if len(row) == 1 or row[1] is None:
        return _format_period_bound(row[0])
    return f"{_format_period_bound(row[0])} a {_format_period_bound(row[1])}"


PAGAMENTOS_UNAVAILABLE_TEXT = (
    "O valor pago ainda não está disponível nesta versão. Por enquanto, a Pinta consulta "
    "as obras federais paralisadas (Obrasgov), o histórico de paralisações, o percentual de "
    "execução física, os municípios e os valores previsto e empenhado."
)

PAGAMENTOS_UNAVAILABLE_TEXT_EN = (
    "Actual amounts paid are not yet available in this version. For now, Pinta queries "
    "stalled Brazilian federal public works (Obrasgov), stoppage history, physical progress, "
    "municipalities, and planned or committed amounts."
)

ENGLISH_ANSWER_INSTRUCTION = (
    "IMPORTANT: Respond in clear, natural English. Format BRL amounts in English style "
    "(e.g., 'R$ 187.3 billion', 'R$ 4.2 million') while keeping Brazilian agency names recognizable."
)


def _agent_coverage_state(db_path: Path, agent: Agent) -> tuple[str, set[str]]:
    """Describe any partial-slice or empty companion tables so the agent never hallucinates zeros."""
    if agent.key != "onca":
        return "", set()
    from pergunte.sqlguard import connect_read_only

    companion = (
        ("obras_municipios", "municípios/IBGE por obra"),
        ("execucao_fisica", "percentual de execução física"),
        ("empenhos_obra", "empenhos ligados às obras"),
        ("pagamentos_obra", "pagamentos da CGU ligados às obras"),
    )
    con = connect_read_only(db_path)
    try:
        tables = {r[0].lower() for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}
        notes: list[str] = []
        if "obras" in tables:
            situacoes = {
                str(r[0]).strip()
                for r in con.execute("SELECT DISTINCT situacao FROM obras WHERE coalesce(situacao, '') <> ''").fetchall()
            }
            if situacoes == {"Paralisada"}:
                notes.append(
                    "Recorte atual da base: a tabela obras contém apenas as obras atualmente com situacao = 'Paralisada' "
                    "(e paralisacoes contém o histórico completo de paralisações e cancelamentos). Se perguntarem sobre "
                    "obras concluídas, em execução ou o total geral de todas as obras federais, informe claramente que "
                    "esta carga inicial traz apenas obras atualmente paralisadas."
                )
        empty_names: set[str] = set()
        empty_desc: list[str] = []
        for table, desc in companion:
            if table not in tables or con.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0:
                empty_names.add(table)
                empty_desc.append(f"{table} ({desc})")
        if "pagamentos_obra" in empty_names:
            notes.append(
                "Regra de pagamentos nesta versão: o valor pago ainda não está disponível nesta versão "
                "(a tabela pagamentos_obra está vazia). Se a pergunta pedir valor pago ou pagamentos de obras, "
                "responda exatamente que o valor pago ainda não está disponível nesta versão — sem número, sem R$ 0 "
                "e sem dizer 'pagamentos encontrados para 0 de X obras' — e marque answers_question como false."
            )
        if empty_desc:
            notes.append(
                "Tabelas ainda sem registros nesta carga inicial: "
                + ", ".join(empty_desc)
                + ". NÃO responda que o valor pago, empenhado ou percentual é zero quando depender dessas tabelas; "
                "explique honestamente que esses dados complementares ainda não foram carregados nesta versão inicial da base."
            )
    finally:
        con.close()
    return "\n".join(notes), empty_names


def _call_classify(llm: LLM, question: str, prompt: str):
    try:
        return llm.classify(question, prompt=prompt)
    except TypeError:
        return llm.classify(question)


def _call_generate(llm: LLM, question: str, schema: str, previous: list[tuple[str, str]], prompt: str):
    if prompt != prompts.GENERATE:
        try:
            return llm.generate_sql(question, schema, previous, prompt=prompt)
        except TypeError:
            pass
    return llm.generate_sql(question, schema, previous)


def _call_answer(llm: LLM, question: str, sql: str, result: QueryResult, context: str, prompt: str):
    if prompt != prompts.ANSWER:
        try:
            return llm.answer(question, sql, result, context=context, prompt=prompt)
        except TypeError:
            pass
    return llm.answer(question, sql, result, context=context)


def build_graph(llm: LLM, db_path: Path, agent: Agent = AGENTS["tuca"], max_attempts: int | None = 3):
    limit = max_attempts if max_attempts is not None else SAFETY_CEILING
    period = _loaded_period(db_path, agent.period_sql)
    coverage_notes, empty_tables = _agent_coverage_state(db_path, agent)
    extra_block = f"\n\n{coverage_notes}" if coverage_notes else ""
    schema = f"{schema_prompt(agent.schema_file)}\n\nPeríodo carregado na base: {period}. Não há dados fora desse intervalo.{extra_block}"
    answer_context = f"Período carregado na base: {period}.{extra_block}"

    def classify(s: State) -> State:
        ok, _, usage = _call_classify(llm, s["question"], agent.classify_prompt)
        return {"in_scope": ok, "cost": s.get("cost", 0.0) + usage.cost_usd}

    def generate(s: State) -> State:
        sql, usage = _call_generate(llm, s["question"], schema, s.get("previous", []), agent.generate_prompt)
        return {"sql": sql, "attempts": s.get("attempts", 0) + 1, "cost": s["cost"] + usage.cost_usd}

    def execute(s: State) -> State:
        try:
            result = run_query(s["sql"], db_path, allowed_tables=agent.tables)
        except Exception as e:  # SqlRejected, TimeoutError or any DuckDB error: all go back to the model
            return {"result": None, "previous": s.get("previous", []) + [(s["sql"], str(e))]}
        empty = not result.rows or (len(result.rows) == 1 and all(v is None for v in result.rows[0]))
        if empty:
            if not s.get("empty_retried"):
                return {
                    "result": None,
                    "empty_retried": True,
                    "previous": s.get("previous", []) + [(s["sql"], EMPTY_FEEDBACK)],
                }
        return {"result": result}

    def respond(s: State) -> State:
        is_en = s.get("idioma") == "en"
        if agent.key == "onca" and "pagamentos_obra" in empty_tables and any(t in (s.get("sql") or "").lower() for t in ("pagamentos_obra", "pagamentos_por_obra")):
            msg = PAGAMENTOS_UNAVAILABLE_TEXT_EN if is_en else PAGAMENTOS_UNAVAILABLE_TEXT
            return {"text": msg, "status": "ok", "answers": False, "cost": s["cost"]}
        ctx = f"{answer_context}\n\n{ENGLISH_ANSWER_INSTRUCTION}" if is_en else answer_context
        text, answers, usage = _call_answer(
            llm,
            s["question"],
            s["sql"],
            s["result"],
            context=ctx,
            prompt=agent.answer_prompt,
        )
        return {"text": text, "status": "ok", "answers": answers, "cost": s["cost"] + usage.cost_usd}

    def give_up(s: State) -> State:
        if s.get("idioma") == "en":
            return {"text": f"I couldn't answer after {s['attempts']} attempts.", "status": "failed"}
        return {"text": f"Não consegui responder depois de {s['attempts']} tentativas.", "status": "failed"}

    def out_of_scope(s: State) -> State:
        msg = agent.out_of_scope_text_en if s.get("idioma") == "en" else agent.out_of_scope_text
        return {"text": msg, "status": "out_of_scope", "sql": None, "attempts": 0}

    def after_classify(s: State) -> str:
        return "generate" if s["in_scope"] else "out_of_scope"

    def after_execute(s: State) -> str:
        if s.get("result") is not None:
            return "respond"
        return "generate" if s["attempts"] < limit else "give_up"

    g = StateGraph(State)
    for name, fn in [("classify", classify), ("generate", generate), ("execute", execute),
                     ("respond", respond), ("give_up", give_up), ("out_of_scope", out_of_scope)]:
        g.add_node(name, fn)
    g.add_edge(START, "classify")
    g.add_conditional_edges("classify", after_classify, ["generate", "out_of_scope"])
    g.add_edge("generate", "execute")
    g.add_conditional_edges("execute", after_execute, ["respond", "generate", "give_up"])
    for end in ("respond", "give_up", "out_of_scope"):
        g.add_edge(end, END)
    return g.compile()


def ask(graph, question: str, callbacks: list | None = None, idioma: Literal["pt", "en"] = "pt") -> AskResult:
    config = {"recursion_limit": 4 * SAFETY_CEILING + 10}
    if callbacks:
        config["callbacks"] = callbacks
    s = graph.invoke(
        {"question": question, "idioma": idioma, "previous": [], "attempts": 0, "cost": 0.0},
        config=config,
    )
    result: QueryResult | None = s.get("result")
    answers = s.get("answers", True)
    # a result that answers some other question is not shown: the sentence explains, the data stays out
    ok = s["status"] == "ok" and result is not None and answers
    return AskResult(
        status=s["status"],
        text=s["text"],
        sql=s.get("sql"),
        attempts=s.get("attempts", 0),
        columns=result.columns if ok else [],
        rows=[[_json_value(v) for v in row] for row in result.rows] if ok else [],
        truncated=result.truncated if ok else False,
        chart=choose_chart(result.columns, result.rows) if ok else None,
        cost_usd=s["cost"],
        answers_question=answers,
    )
