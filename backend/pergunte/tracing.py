"""Langfuse tracing. Without LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY every call is a no-op."""

import os


def enabled() -> bool:
    return bool(os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"))


def new_trace() -> tuple[str | None, list]:
    """A trace id and the LangGraph callbacks that write the graph's spans into it."""
    if not enabled():
        return None, []
    from langfuse import Langfuse, get_client
    from langfuse.langchain import CallbackHandler

    get_client()  # reads the keys from the environment
    trace_id = Langfuse.create_trace_id()
    return trace_id, [CallbackHandler(trace_context={"trace_id": trace_id})]


def score(trace_id: str | None, *, status: str, attempts: int, cost_usd: float) -> None:
    if trace_id is None or not enabled():
        return
    from langfuse import get_client

    lf = get_client()
    lf.create_score(trace_id=trace_id, name="status", value=status, data_type="CATEGORICAL")
    lf.create_score(trace_id=trace_id, name="attempts", value=float(attempts))
    lf.create_score(trace_id=trace_id, name="cost_usd", value=cost_usd)
