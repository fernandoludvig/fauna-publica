import duckdb
import pytest

from fakes import FakeLLM
from pergunte.graph import ask, build_graph

GOOD = "SELECT sum(valor_pago) AS total FROM despesas"
EMPTY = "SELECT sum(valor_pago) AS total FROM despesas WHERE uf = 'XX' GROUP BY uf"


def run(llm, db_path, q="Quanto foi pago?", **kw):
    return ask(build_graph(llm, db_path, **kw), q)


def test_out_of_scope_skips_sql(db_path):
    llm = FakeLLM(in_scope=False)
    r = run(llm, db_path)
    assert r.status == "out_of_scope"
    assert r.sql is None and r.attempts == 0
    assert llm.generate_calls == []
    assert "não está nesta base" in r.text


def test_success_first_try(db_path):
    r = run(FakeLLM(sqls=[GOOD]), db_path)
    assert r.status == "ok" and r.attempts == 1
    assert r.chart == "number"
    assert r.columns == ["total"]
    assert isinstance(r.rows[0][0], float)


def test_error_then_fix(db_path):
    llm = FakeLLM(sqls=["SELECT coluna_inexistente FROM despesas", GOOD])
    r = run(llm, db_path)
    assert r.status == "ok" and r.attempts == 2
    previous = llm.generate_calls[1]
    assert previous[0][0].startswith("SELECT coluna_inexistente")
    assert "coluna_inexistente" in previous[0][1]


def test_rejected_sql_counts_as_attempt(db_path):
    r = run(FakeLLM(sqls=["DROP TABLE despesas", GOOD]), db_path)
    assert r.attempts == 2 and r.status == "ok"
    con = duckdb.connect(str(db_path), read_only=True)
    assert con.execute("SELECT count(*) FROM despesas").fetchone()[0] == 6


def test_gives_up_after_three(db_path):
    llm = FakeLLM(sqls=["SELECT x FROM despesas", "SELECT y FROM despesas", "SELECT z FROM despesas"])
    r = run(llm, db_path)
    assert r.status == "failed" and r.attempts == 3
    assert r.sql == "SELECT z FROM despesas"
    assert llm.answer_calls == []
    assert r.text.startswith("Não consegui responder")


def test_empty_result_retries_once_then_answers(db_path):
    llm = FakeLLM(sqls=[EMPTY, EMPTY])
    r = run(llm, db_path)
    assert r.attempts == 2 and r.status == "ok"
    assert "resultado vazio" in llm.generate_calls[1][0][1]
    assert r.text == llm.answer_text


def test_cost_sums_all_calls(db_path):
    r = run(FakeLLM(sqls=["SELECT x FROM despesas", GOOD]), db_path)
    assert r.cost_usd == pytest.approx(0.004)


def test_answer_receives_sql_and_result(db_path):
    llm = FakeLLM(sqls=[GOOD])
    run(llm, db_path)
    _, sql, result = llm.answer_calls[0]
    assert "valor_pago" in sql and result.columns == ["total"]


def test_no_cap_still_has_safety_ceiling(db_path):
    llm = FakeLLM(sqls=["SELECT x FROM despesas"] * 20)
    r = run(llm, db_path, max_attempts=None)
    assert r.status == "failed" and r.attempts == 15


def test_loaded_period_reaches_generator_and_answer(db_path):
    llm = FakeLLM(sqls=[GOOD])
    run(llm, db_path)
    assert "Período carregado na base: 2024-11 a 2024-11" in llm.schemas[0]
    assert "2024-11 a 2024-11" in llm.answer_contexts[0]


def test_empty_feedback_forbids_dropping_filters():
    from pergunte.graph import EMPTY_FEEDBACK

    text = EMPTY_FEEDBACK.lower()
    assert "não remova" in text and "fora do período" in text


def test_answer_that_does_not_answer_drops_the_data(db_path):
    llm = FakeLLM(sqls=[GOOD], answers_question=False)
    r = run(llm, db_path)
    assert r.status == "ok" and r.answers_question is False
    assert r.chart is None and r.rows == []
