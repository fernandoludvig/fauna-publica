import pytest
from fastapi.testclient import TestClient

from fakes import FakeLLM
from pergunte.api import create_app

GOOD = "SELECT sum(valor_pago) AS total FROM despesas"


@pytest.fixture
def make(db_path, big_db_path, tmp_path):
    def _make(llm=None, cap=0.90, per_ip=20, db=None, estimate=0.001):
        app = create_app(
            llm=llm or FakeLLM(sqls=[GOOD] * 10),
            db_path=db or db_path,
            guard_path=tmp_path / "guard.sqlite",
            cap_usd=cap,
            per_ip_per_day=per_ip,
            estimate_usd=estimate,
        )
        return TestClient(app), app

    return _make


def test_ask_ok(make):
    client, _ = make()
    r = client.post("/api/ask", json={"question": "Quanto foi pago?"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["chart"] == "number" and body["attempts"] == 1


def test_rejects_long_question(make):
    client, _ = make()
    assert client.post("/api/ask", json={"question": "x" * 301}).status_code == 400
    assert client.post("/api/ask", json={"question": "   "}).status_code == 400


def test_cache_hit_spends_nothing(make):
    client, app = make()
    client.post("/api/ask", json={"question": "Quanto foi pago?"})
    spent = app.state.budget.spent_today()
    r = client.post("/api/ask", json={"question": "quanto foi PAGO?"})
    assert r.status_code == 200 and r.json()["cached"] is True
    assert app.state.budget.spent_today() == spent


def test_budget_exhausted_returns_503(make):
    client, _ = make(cap=0.0005, estimate=0.001)
    r = client.post("/api/ask", json={"question": "Quanto foi pago?"})
    assert r.status_code == 503 and r.json()["error"] == "teto_diario"


def test_rate_limit_returns_429(make):
    client, _ = make(per_ip=1)
    assert client.post("/api/ask", json={"question": "a?"}).status_code == 200
    r = client.post("/api/ask", json={"question": "b?"})
    assert r.status_code == 429 and r.json()["error"] == "limite_diario_visitante"


def test_truncated_flag_passes_through(make, big_db_path):
    client, _ = make(llm=FakeLLM(sqls=["SELECT mes FROM despesas"]), db=big_db_path)
    body = client.post("/api/ask", json={"question": "todas as linhas"}).json()
    assert body["truncated"] is True and len(body["rows"]) == 1000


def test_model_error_becomes_failed_answer(make):
    class Broken(FakeLLM):
        def classify(self, question):
            raise RuntimeError("api down")

    client, app = make(llm=Broken())
    r = client.post("/api/ask", json={"question": "Quanto foi pago?"})
    assert r.status_code == 200 and r.json()["status"] == "failed"
    assert app.state.budget.spent_today() > 0  # the reservation is charged, never silently dropped


def test_meta_has_download_date(make):
    client, _ = make()
    body = client.get("/api/meta").json()
    assert len(body["baixado_em"]) == 10 and body["baixado_em"][2] == "/"
    assert body["periodo"] == {"inicio": "2024-11", "fim": "2024-11"}
    assert body["registros"] == 6
    assert len(body["exemplos"]) == 8
    assert all(set(e) == {"categoria", "pergunta"} for e in body["exemplos"])


def test_spoofed_forwarded_for_does_not_reset_quota(make, monkeypatch):
    # the proxy appends the real client IP at the end; the first values are whatever the client sent
    monkeypatch.setenv("TRUST_PROXY", "1")
    client, _ = make(per_ip=1)
    h1 = {"x-forwarded-for": "1.1.1.1, 203.0.113.9"}
    h2 = {"x-forwarded-for": "9.9.9.9, 203.0.113.9"}
    assert client.post("/api/ask", json={"question": "a?"}, headers=h1).status_code == 200
    assert client.post("/api/ask", json={"question": "b?"}, headers=h2).status_code == 429


def test_non_answer_is_not_cached(make):
    client, app = make(llm=FakeLLM(sqls=[GOOD] * 4, answers_question=False))
    client.post("/api/ask", json={"question": "Quanto foi pago em 2026?"})
    assert app.state.cache.get("Quanto foi pago em 2026?") is None


def test_empty_result_is_not_cached(make):
    empty = "SELECT uf, sum(valor_pago) FROM despesas WHERE uf = 'XX' GROUP BY uf"
    client, app = make(llm=FakeLLM(sqls=[empty, empty]))
    client.post("/api/ask", json={"question": "quanto pagou XX?"})
    assert client.post("/api/ask", json={"question": "quanto pagou XX?"}).json()["cached"] is False


def test_tracing_failure_does_not_break_the_answer(make, monkeypatch):
    from pergunte import tracing

    def boom(*a, **k):
        raise RuntimeError("langfuse down")

    monkeypatch.setattr(tracing, "new_trace", boom)
    monkeypatch.setattr(tracing, "score", boom)
    client, app = make()
    r = client.post("/api/ask", json={"question": "Quanto foi pago?"})
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert app.state.cache.get("Quanto foi pago?") is not None


def test_default_cors_allows_the_local_front(make, monkeypatch):
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
    client, _ = make()
    r = client.options("/api/ask", headers={"origin": "http://localhost:3200", "access-control-request-method": "POST"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3200"


def test_module_app_is_built_once(monkeypatch, db_path, tmp_path):
    import pergunte.api as api

    monkeypatch.setenv("FAKE_LLM", "1")
    monkeypatch.setenv("DB_PATH", str(db_path))
    monkeypatch.setenv("GUARD_PATH", str(tmp_path / "g.sqlite"))
    monkeypatch.setattr(api, "_app", None, raising=False)
    assert api.app is api.app
