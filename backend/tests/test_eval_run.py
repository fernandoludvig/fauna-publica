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


def test_score_case_accepts_onca_tables(tmp_path):
    import duckdb
    from pergunte.agents import AGENTS

    db = tmp_path / "onca.duckdb"
    con = duckdb.connect(str(db))
    con.execute("CREATE TABLE obras (id VARCHAR, situacao VARCHAR)")
    con.execute("INSERT INTO obras VALUES ('1', 'Paralisada'), ('2', 'Concluída')")
    con.close()

    case = {"id": "O01", "question": "Quantas paradas?", "reference_sql": "SELECT count(*) FROM obras WHERE situacao = 'Paralisada'"}
    assert score_case(case, res("ok", ["n"], [[1]]), db, allowed_tables=AGENTS["onca"].tables)


def test_golden_onca_sql_valid_and_executable(tmp_path):
    import json
    from pathlib import Path
    import duckdb
    from evals.run import load_golden
    from pergunte.agents import AGENTS
    from pergunte.obras_load import load_obras
    from pergunte.sqlguard import run_query

    fixtures = Path(__file__).parent / "fixtures" / "obrasgov"

    class _Resp:
        def __init__(self, p):
            self._p = p

        def raise_for_status(self):
            pass

        def json(self):
            return self._p

    pages = {
        "data-atualizacao": json.loads((fixtures / "data_atualizacao.json").read_text(encoding="utf-8")),
        "projeto-investimento": json.loads((fixtures / "projetos.json").read_text(encoding="utf-8")),
        "geometria": json.loads((fixtures / "geometria.json").read_text(encoding="utf-8")),
        "historico-situacao-cancelada-paralisada": json.loads((fixtures / "paralisacoes.json").read_text(encoding="utf-8")),
        "execucao-fisica": json.loads((fixtures / "execucao_fisica.json").read_text(encoding="utf-8")),
        "empenho": json.loads((fixtures / "empenho.json").read_text(encoding="utf-8")),
    }

    class _Client:
        def get(self, url, params=None):
            return _Resp(pages[url.rstrip("/").split("/")[-1]])

    from datetime import date
    from pergunte.pagamentos_load import load_pagamentos_period

    db = tmp_path / "onca.duckdb"
    con = duckdb.connect(str(db))
    load_obras(con, client=_Client(), state_dir=tmp_path / "state", pause_s=0)
    zbytes = (Path(__file__).parent / "fixtures" / "cgu" / "20241203_Despesas.zip").read_bytes()

    class _CguResp:
        status_code = 200
        content = zbytes

        def raise_for_status(self):
            pass

    class _CguClient:
        def get(self, url):
            return _CguResp()

    load_pagamentos_period(con, desde=date(2024, 12, 3), ate=date(2024, 12, 3), client=_CguClient(), pause_s=0)
    con.close()

    cases = load_golden(Path(__file__).parents[1] / "evals" / "golden_onca.jsonl")
    assert len(cases) >= 38
    out_of_scope = [c for c in cases if c.get("expect") == "out_of_scope"]
    assert len(out_of_scope) >= 6
    for c in cases:
        if "reference_sql" in c:
            run_query(c["reference_sql"], db, allowed_tables=AGENTS["onca"].tables)


def test_router_eval_scores_and_writes_report(tmp_path):
    from pathlib import Path
    from evals.run import load_golden, run_router_eval
    from fakes import FakeLLM

    cases = load_golden(Path(__file__).parents[1] / "evals" / "router.jsonl")
    assert len(cases) >= 20
    assert {c["expect"] for c in cases} == {"tuca", "onca", "fora"}

    report = tmp_path / "report_router.md"
    summary = run_router_eval(FakeLLM(route_to="onca"), cases[:3], report, model="fake")
    assert summary["questions"] == 3
    assert report.exists()
    assert "Router eval report" in report.read_text(encoding="utf-8")

