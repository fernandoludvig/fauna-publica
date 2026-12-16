"""HTTP API. Order on every question: validate → cache → visitor quota → budget → router/agent.

    uvicorn pergunte.api:app   (reads DB_PATH, GUARD_PATH, DAILY_CAP_USD, MODEL from the environment)
"""

import os
from dataclasses import asdict
from pathlib import Path
from typing import Literal

import duckdb
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from pergunte import tracing
from pergunte.agents import AGENTS, TUCA_EXAMPLES
from pergunte.graph import AskResult, ask, build_graph
from pergunte.guard import AnswerCache, Budget, RateLimiter

MAX_QUESTION_CHARS = 300
EXAMPLES = TUCA_EXAMPLES
FORA_TEXT = (
    "Esse dado não está nas bases da Fauna Pública. Aqui você pode perguntar ao Tuca sobre "
    "despesas do orçamento federal (2023 em diante) ou à Onça sobre obras públicas federais (Obrasgov)."
)


class Question(BaseModel):
    question: str
    agente: Literal["tuca", "onca"] | None = None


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


def _existing_tables(con: duckdb.DuckDBPyConnection) -> set[str]:
    return {r[0].lower() for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}


def _meta(db_path: Path) -> tuple[dict, set[str]]:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        tables = _existing_tables(con)
        inicio, fim, registros = con.execute("SELECT min(mes), max(mes), count(*) FROM despesas").fetchone()
        (baixado,) = con.execute("SELECT max(baixado_em) FROM carga").fetchone()

        tuca_periodo = {"inicio": inicio.strftime("%Y-%m"), "fim": fim.strftime("%Y-%m")}
        agentes: dict[str, dict] = {
            "tuca": {
                "nome": AGENTS["tuca"].nome,
                "periodo": tuca_periodo,
                "registros": registros,
                "exemplos": AGENTS["tuca"].exemplos,
            }
        }
        available = {"tuca"}

        if {"obras", "obras_carga"} <= tables:
            (n_obras,) = con.execute("SELECT count(*) FROM obras").fetchone()
            (atualizado,) = con.execute("SELECT max(atualizado_em) FROM obras_carga").fetchone()
            onca_data = atualizado.strftime("%Y-%m-%d") if atualizado else ""
            has_pagamentos = (
                "pagamentos_obra" in tables and con.execute("SELECT count(*) FROM pagamentos_obra").fetchone()[0] > 0
            )
            has_execucao = (
                "execucao_fisica" in tables and con.execute("SELECT count(*) FROM execucao_fisica").fetchone()[0] > 0
            )
            onca_exemplos = [
                ex
                for ex in AGENTS["onca"].exemplos
                if (has_pagamentos or "pago" not in ex["pergunta"].lower())
                and (has_execucao or "execução física" not in ex["pergunta"].lower())
            ]
            agentes["onca"] = {
                "nome": AGENTS["onca"].nome,
                "periodo": {"atualizado_em": onca_data},
                "registros": n_obras,
                "exemplos": onca_exemplos,
            }
            available.add("onca")
    finally:
        con.close()

    meta = {
        "baixado_em": baixado.strftime("%d/%m/%Y"),
        "periodo": tuca_periodo,
        "registros": registros,
        "exemplos": EXAMPLES,
        "agentes": agentes,
    }
    return meta, available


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

    app = FastAPI(title="Fauna Pública")
    origins = [o for o in os.environ.get("ALLOWED_ORIGINS", "http://localhost:3200").split(",") if o]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"], allow_headers=["content-type"])
    app.state.budget = Budget(guard_path, cap_usd=cap)
    app.state.limiter = RateLimiter(guard_path, per_ip_per_day=per_ip_per_day)
    meta, available = _meta(db_path)
    onca_stamp = meta["agentes"].get("onca", {}).get("periodo", {}).get("atualizado_em", "")
    ns = f"{meta['periodo']['inicio']}..{meta['periodo']['fim']}" + (f"|onca:{onca_stamp}" if onca_stamp else "")
    app.state.cache = AnswerCache(guard_path, namespace=ns)
    graphs = {key: build_graph(llm, db_path, agent=AGENTS[key], max_attempts=max_attempts) for key in available}

    @app.get("/api/meta")
    def get_meta():
        return meta

    @app.post("/api/ask")
    def post_ask(body: Question, request: Request):
        question = body.question.strip()
        if not question or len(question) > MAX_QUESTION_CHARS:
            return JSONResponse({"error": "pergunta_invalida", "max_chars": MAX_QUESTION_CHARS}, status_code=400)
        cache_agent = body.agente or ""
        cached = app.state.cache.get(question, agente=cache_agent)
        if cached is not None:
            return {**cached, "cached": True}
        if not app.state.limiter.allow(_client_ip(request)):
            return JSONResponse({"error": "limite_diario_visitante"}, status_code=429)
        reservation = app.state.budget.reserve(estimate_usd)
        if reservation is None:
            return JSONResponse({"error": "teto_diario"}, status_code=503)

        trace_id, callbacks = _safe(tracing.new_trace, default=(None, []))
        chosen: str = body.agente or "tuca"
        route_cost = 0.0
        try:
            if body.agente is None:
                chosen, route_usage = llm.route(question)
                route_cost = route_usage.cost_usd
            if chosen == "fora":
                result = AskResult("out_of_scope", FORA_TEXT, None, 0, [], [], False, None, route_cost)
            elif chosen not in graphs:
                result = AskResult(
                    "failed",
                    f"O agente {chosen} ainda não está carregado nesta base.",
                    None,
                    0,
                    [],
                    [],
                    False,
                    None,
                    route_cost,
                )
            else:
                result = ask(graphs[chosen], question, callbacks=callbacks)
                result.cost_usd += route_cost
            app.state.budget.settle(reservation, result.cost_usd)
        except Exception:
            # the real cost is unknown after a model or API error: charge the reservation
            app.state.budget.settle(reservation, estimate_usd)
            result = AskResult("failed", "Não consegui responder agora. Tente de novo em instantes.", None, 0, [], [], False, None, estimate_usd)
        _safe(tracing.score, trace_id, status=result.status, attempts=result.attempts, cost_usd=result.cost_usd)
        payload = {**asdict(result), "agente": chosen}
        answered = result.status == "ok" and result.answers_question and bool(result.rows)
        if result.status == "out_of_scope" or answered:  # an empty or substituted result may be a bad query: retry it next time
            app.state.cache.put(question, payload, agente=cache_agent)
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
