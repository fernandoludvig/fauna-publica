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

from pergunte import schema_prompt
from pergunte.chart import Chart, choose_chart
from pergunte.llm import LLM
from pergunte.sqlguard import QueryResult, run_query

SAFETY_CEILING = 15  # used only when the cap is disabled for the loop experiment
EMPTY_FEEDBACK = (
    "resultado vazio. Confira acentos e grafia dos filtros de texto. Se a pergunta pede um mês fora do período "
    "carregado, o vazio está correto: repita a mesma consulta. Não remova nem afrouxe filtros só para ter linhas."
)
OUT_OF_SCOPE_TEXT = (
    "Esse dado não está nesta base. Ela tem a execução da despesa do governo federal "
    "(empenhado, liquidado e pago) por órgão, função, programa, elemento de despesa, UF e emenda, de 2023 em diante."
)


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


def _loaded_period(db_path: Path) -> str:
    from pergunte.sqlguard import connect_read_only

    con = connect_read_only(db_path)
    try:
        inicio, fim = con.execute("SELECT min(mes), max(mes) FROM despesas").fetchone()
    finally:
        con.close()
    return f"{inicio:%Y-%m} a {fim:%Y-%m}"


def build_graph(llm: LLM, db_path: Path, max_attempts: int | None = 3):
    limit = max_attempts if max_attempts is not None else SAFETY_CEILING
    period = _loaded_period(db_path)
    schema = f"{schema_prompt()}\n\nPeríodo carregado na base: {period}. Não há dados fora desse intervalo."

    def classify(s: State) -> State:
        ok, _, usage = llm.classify(s["question"])
        return {"in_scope": ok, "cost": s.get("cost", 0.0) + usage.cost_usd}

    def generate(s: State) -> State:
        sql, usage = llm.generate_sql(s["question"], schema, s.get("previous", []))
        return {"sql": sql, "attempts": s.get("attempts", 0) + 1, "cost": s["cost"] + usage.cost_usd}

    def execute(s: State) -> State:
        try:
            result = run_query(s["sql"], db_path)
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
        text, answers, usage = llm.answer(s["question"], s["sql"], s["result"], context=f"Período carregado na base: {period}.")
        return {"text": text, "status": "ok", "answers": answers, "cost": s["cost"] + usage.cost_usd}

    def give_up(s: State) -> State:
        return {"text": f"Não consegui responder depois de {s['attempts']} tentativas.", "status": "failed"}

    def out_of_scope(s: State) -> State:
        return {"text": OUT_OF_SCOPE_TEXT, "status": "out_of_scope", "sql": None, "attempts": 0}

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


def ask(graph, question: str, callbacks: list | None = None) -> AskResult:
    config = {"recursion_limit": 4 * SAFETY_CEILING + 10}
    if callbacks:
        config["callbacks"] = callbacks
    s = graph.invoke({"question": question, "previous": [], "attempts": 0, "cost": 0.0}, config=config)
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
