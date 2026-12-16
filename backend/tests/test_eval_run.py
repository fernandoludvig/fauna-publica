from evals.run import score_case
from pergunte.graph import AskResult


def res(status, columns=(), rows=()):
    return AskResult(status=status, text="", sql=None, attempts=1, columns=list(columns), rows=[list(r) for r in rows],
                     truncated=False, chart=None, cost_usd=0.0)


def test_out_of_scope_case_passes_only_when_refused(db_path):
    case = {"id": "X01", "question": "salário?", "expect": "out_of_scope"}
    assert score_case(case, res("out_of_scope"), db_path)
    assert not score_case(case, res("ok", ["n"], [[1]]), db_path)


def test_answer_case_compares_with_reference(db_path):
    case = {"id": "Q", "question": "?", "reference_sql": "SELECT count(*) FROM despesas", "ordered": False}
    assert score_case(case, res("ok", ["n"], [[6]]), db_path)
    assert not score_case(case, res("ok", ["n"], [[7]]), db_path)
    assert not score_case(case, res("failed"), db_path)


def test_alternative_reference_is_accepted(db_path):
    case = {"id": "Q", "question": "?", "reference_sql": "SELECT count(*) FROM despesas",
            "also_accept_sql": ["SELECT count(*) - 1 FROM despesas"], "ordered": False}
    assert score_case(case, res("ok", ["n"], [[5]]), db_path)
    assert not score_case(case, res("ok", ["n"], [[4]]), db_path)


def test_measure_only_case_never_fails_the_score(db_path):
    case = {"id": "S01", "question": "?", "expect": "measure_only"}
    assert score_case(case, res("failed"), db_path)
