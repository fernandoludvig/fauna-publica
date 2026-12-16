import os
from pathlib import Path

import pytest

from pergunte.llm import PRICES, Usage, cost_usd, estimate_question_usd


def test_cost_haiku():
    assert cost_usd("claude-haiku-5-5", Usage(input_tokens=1_000_000, output_tokens=1_000_000)) == pytest.approx(0.60)


def test_cost_counts_cache_reads_and_writes():
    # reads at 0.1x and 5-minute writes at 1.25x the input rate
    u = Usage(input_tokens=0, output_tokens=0, cache_read_tokens=1_000_000, cache_write_tokens=1_000_000)
    assert cost_usd("claude-haiku-5-5", u) == pytest.approx(0.01 + 0.125)


def test_unknown_model_raises():
    with pytest.raises(KeyError):
        cost_usd("x", Usage())


def test_estimate_is_conservative_and_under_cap():
    est = estimate_question_usd("claude-haiku-5-5")
    assert 0.001 < est < 0.02  # ~75 worst-case reservations fit under the US$ 0.90 cap
    assert set(PRICES) >= {"claude-haiku-5-5", "claude-sonnet-5-5"}


def test_tracing_noop_without_keys(monkeypatch):
    for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(k, raising=False)
    from pergunte import tracing

    trace_id, callbacks = tracing.new_trace()
    assert trace_id is None and callbacks == []
    tracing.score(None, status="ok", attempts=1, cost_usd=0.0)  # must not raise


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="needs ANTHROPIC_API_KEY")
def test_live_smoke():
    from pergunte.graph import ask, build_graph
    from pergunte.llm import ClaudeLLM

    db = Path(__file__).parents[1] / "data" / "orcamento.duckdb"
    r = ask(build_graph(ClaudeLLM(), db), "Quanto foi pago em novembro de 2024?")
    assert r.status == "ok" and r.attempts <= 3


class _StubMessages:
    def __init__(self, parsed, stop_reason="end_turn"):
        self.parsed, self.stop_reason, self.calls = parsed, stop_reason, []

    def parse(self, **kw):
        from types import SimpleNamespace

        self.calls.append(kw)
        usage = SimpleNamespace(input_tokens=1000, output_tokens=100, cache_read_input_tokens=4000, cache_creation_input_tokens=0)
        return SimpleNamespace(usage=usage, stop_reason=self.stop_reason, parsed_output=self.parsed)


def _client(parsed, stop_reason="end_turn"):
    from types import SimpleNamespace

    return SimpleNamespace(messages=_StubMessages(parsed, stop_reason))


def test_generate_sql_caches_schema_and_prices_usage():
    from pergunte.llm import ClaudeLLM, _Sql

    client = _client(_Sql(sql="SELECT 1"))
    sql, usage = ClaudeLLM(client=client).generate_sql("q", "SCHEMA", [("SELECT x", "erro x")])
    kw = client.messages.calls[0]
    assert sql == "SELECT 1"
    assert kw["system"][1] == {"type": "text", "text": "SCHEMA", "cache_control": {"type": "ephemeral"}}
    assert "erro x" in kw["messages"][0]["content"]
    assert usage.cost_usd == pytest.approx((1000 * 0.10 + 100 * 0.50 + 4000 * 0.01) / 1e6)


def test_refusal_raises():
    from pergunte.llm import ClaudeLLM, LLMRefused

    with pytest.raises(LLMRefused):
        ClaudeLLM(client=_client(None, "refusal")).classify("q")


def test_estimate_covers_every_output_token_the_calls_can_produce():
    from pergunte.llm import MAX_TOKENS

    worst_output = MAX_TOKENS["classify"] + 3 * MAX_TOKENS["generate"] + MAX_TOKENS["answer"]
    assert estimate_question_usd("claude-haiku-5-5") >= cost_usd("claude-haiku-5-5", Usage(output_tokens=worst_output))


def test_calls_use_the_max_tokens_the_estimate_assumes():
    from pergunte.llm import MAX_TOKENS, ClaudeLLM, _Scope

    client = _client(_Scope(in_scope=True, reason=""))
    ClaudeLLM(client=client).classify("q")
    assert client.messages.calls[0]["max_tokens"] == MAX_TOKENS["classify"]


def test_classify_accepts_custom_prompt():
    from pergunte.llm import ClaudeLLM, _Scope

    client = _client(_Scope(in_scope=True, reason=""))
    ClaudeLLM(client=client).classify("q", prompt="PROMPT_PERSONALIZADO")
    assert client.messages.calls[0]["system"] == [{"type": "text", "text": "PROMPT_PERSONALIZADO"}]


def test_route_returns_agent_and_uses_max_tokens():
    from pergunte.llm import MAX_TOKENS, ClaudeLLM, _Route

    client = _client(_Route(agente="onca"))
    agente, usage = ClaudeLLM(client=client).route("Quantas obras paradas no MA?")
    assert agente == "onca"
    assert usage.cost_usd > 0
    assert client.messages.calls[0]["max_tokens"] == MAX_TOKENS["route"]


def test_estimate_covers_router_call():
    from pergunte.llm import MAX_TOKENS

    worst_output = MAX_TOKENS["route"] + MAX_TOKENS["classify"] + 3 * MAX_TOKENS["generate"] + MAX_TOKENS["answer"]
    assert estimate_question_usd("claude-haiku-5-5") >= cost_usd("claude-haiku-5-5", Usage(output_tokens=worst_output))


