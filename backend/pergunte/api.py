"""HTTP API. Order on every question: validate → cache → visitor quota → budget → agent.

    uvicorn pergunte.api:app   (reads DB_PATH, GUARD_PATH, DAILY_CAP_USD, MODEL from the environment)
"""

import os
from dataclasses import asdict
from pathlib import Path

import duckdb
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from pergunte import tracing
from pergunte.graph import AskResult, ask, build_graph
from pergunte.guard import AnswerCache, Budget, RateLimiter

MAX_QUESTION_CHARS = 300
EXAMPLES = [
    {"categoria": "Ranking de órgãos", "pergunta": "Quais os 5 órgãos que mais pagaram em 2024?"},
    {"categoria": "Evolução mensal", "pergunta": "Quanto o Ministério da Saúde pagou em cada mês de 2025?"},
    {"categoria": "Total geral", "pergunta": "Quanto o governo federal pagou em 2024?"},
    {"categoria": "Emendas por estado", "pergunta": "Quais as 3 UFs com maior valor pago em emendas parlamentares em 2024?"},
    {"categoria": "Tecnologia da informação", "pergunta": "Quanto foi pago com serviços de tecnologia da informação em 2024?"},
    {"categoria": "Educação", "pergunta": "Quanto o Ministério da Educação pagou em cada mês de 2026?"},
    {"categoria": "Série anual", "pergunta": "Quanto o governo federal pagou em cada ano?"},
    {"categoria": "Fora do escopo", "pergunta": "Qual o salário do presidente do Senado?"},
]


class Question(BaseModel):
    question: str


def _safe(fn, *args, default=None, **kwargs):
    """Tracing is optional: a Langfuse outage must not fail the question."""
    try:
        return fn(*args, **kwargs)
    except Exception:
        return default


def _client_ip(request: Request) -> str:
    if os.environ.get("TRUST_PROXY") == "1":
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            # proxies append; the rightmost hop is the one our proxy saw, the rest is client-written
            return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def _meta(db_path: Path) -> dict:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        inicio, fim, registros = con.execute("SELECT min(mes), max(mes), count(*) FROM despesas").fetchone()
        (baixado,) = con.execute("SELECT max(baixado_em) FROM carga").fetchone()
    finally:
        con.close()
    return {
        "baixado_em": baixado.strftime("%d/%m/%Y"),
        "periodo": {"inicio": inicio.strftime("%Y-%m"), "fim": fim.strftime("%Y-%m")},
        "registros": registros,
        "exemplos": EXAMPLES,
    }


def create_app(llm=None, db_path: Path | None = None, guard_path: Path | None = None, cap_usd: float | None = None,
               per_ip_per_day: int | None = None, estimate_usd: float | None = None, max_attempts: int = 3) -> FastAPI:
    model = os.environ.get("MODEL", "claude-haiku-5-5")
    if llm is None and os.environ.get("FAKE_LLM") == "1":
        from pergunte.devfake import DevFakeLLM

        llm = DevFakeLLM()
    if llm is None:
        from pergunte.llm import ClaudeLLM

        llm = ClaudeLLM(model=model)
    if estimate_usd is None:
        from pergunte.llm import estimate_question_usd

        estimate_usd = estimate_question_usd(model)
    db_path = Path(db_path or os.environ.get("DB_PATH", "data/orcamento.duckdb"))
    guard_path = Path(guard_path or os.environ.get("GUARD_PATH", "data/guard.sqlite"))
    cap = cap_usd if cap_usd is not None else float(os.environ.get("DAILY_CAP_USD", "0.90"))
    if per_ip_per_day is None:
        per_ip_per_day = int(os.environ.get("PER_IP_PER_DAY", "20"))

    app = FastAPI(title="Pergunte ao Orçamento")
    origins = [o for o in os.environ.get("ALLOWED_ORIGINS", "http://localhost:3200").split(",") if o]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"], allow_headers=["content-type"])
    app.state.budget = Budget(guard_path, cap_usd=cap)
    app.state.limiter = RateLimiter(guard_path, per_ip_per_day=per_ip_per_day)
    meta = _meta(db_path)
    app.state.cache = AnswerCache(guard_path, namespace=f"{meta['periodo']['inicio']}..{meta['periodo']['fim']}")
    graph = build_graph(llm, db_path, max_attempts=max_attempts)

    @app.get("/api/meta")
    def get_meta():
        return meta

    @app.post("/api/ask")
    def post_ask(body: Question, request: Request):
        question = body.question.strip()
        if not question or len(question) > MAX_QUESTION_CHARS:
            return JSONResponse({"error": "pergunta_invalida", "max_chars": MAX_QUESTION_CHARS}, status_code=400)
        cached = app.state.cache.get(question)
        if cached is not None:
            return {**cached, "cached": True}
        if not app.state.limiter.allow(_client_ip(request)):
            return JSONResponse({"error": "limite_diario_visitante"}, status_code=429)
        reservation = app.state.budget.reserve(estimate_usd)
        if reservation is None:
            return JSONResponse({"error": "teto_diario"}, status_code=503)

        trace_id, callbacks = _safe(tracing.new_trace, default=(None, []))
        try:
            result = ask(graph, question, callbacks=callbacks)
            app.state.budget.settle(reservation, result.cost_usd)
        except Exception:
            # the real cost is unknown after a model or API error: charge the reservation
            app.state.budget.settle(reservation, estimate_usd)
            result = AskResult("failed", "Não consegui responder agora. Tente de novo em instantes.", None, 0, [], [], False, None, estimate_usd)
        _safe(tracing.score, trace_id, status=result.status, attempts=result.attempts, cost_usd=result.cost_usd)
        payload = asdict(result)
        answered = result.status == "ok" and result.answers_question and bool(result.rows)
        if result.status == "out_of_scope" or answered:  # an empty or substituted result may be a bad query: retry it next time
            app.state.cache.put(question, payload)
        return {**payload, "cached": False}

    return app


_app: FastAPI | None = None


def __getattr__(name):  # `uvicorn pergunte.api:app` builds the real app lazily, so importing this module stays cheap
    global _app
    if name != "app":
        raise AttributeError(name)
    if _app is None:
        try:
            _app = create_app()
        except AttributeError as e:  # would otherwise surface as 'Attribute "app" not found'
            raise RuntimeError(f"could not build the app: {e}") from e
    return _app
