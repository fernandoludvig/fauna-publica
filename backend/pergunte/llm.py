"""The model boundary: a small protocol the graph depends on, so tests run without the API,
and the Claude implementation with cost accounting."""

import json
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel

from pergunte import prompts
from pergunte.sqlguard import QueryResult

RouteChoice = Literal["tuca", "onca", "fora"]


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0


class LLM(Protocol):
    def route(self, question: str) -> tuple[RouteChoice, Usage]: ...

    def classify(self, question: str, prompt: str = prompts.CLASSIFY) -> tuple[bool, str, Usage]: ...

    def generate_sql(self, question: str, schema: str, previous: list[tuple[str, str]]) -> tuple[str, Usage]: ...

    def answer(self, question: str, sql: str, result: QueryResult, context: str = "") -> tuple[str, bool, Usage]: ...
    # the bool: does this result answer the question asked? False hides the data on the page


# US$ per million tokens (input, output), prompts up to 100K tokens.
# Source: claude-api skill model table (cached 2026-11-03), checked 2026-12-16.
PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
}
# Cache reads relative to the input rate. Sonnet 5.5 reads at $0.10/MTok (0.05x); Haiku at 0.1x.
CACHE_READ_FACTOR = {"claude-haiku-5-5": 0.10, "claude-sonnet-5-5": 0.05}
CACHE_WRITE_FACTOR = 1.25  # 5-minute TTL


def cost_usd(model: str, usage: Usage) -> float:
    inp, out = PRICES[model]
    return (
        usage.input_tokens * inp
        + usage.output_tokens * out
        + usage.cache_read_tokens * inp * CACHE_READ_FACTOR[model]
        + usage.cache_write_tokens * inp * CACHE_WRITE_FACTOR
    ) / 1_000_000


# Output ceilings per call (thinking included). The reservation below is derived from these.
MAX_TOKENS = {"route": 500, "classify": 1_000, "generate": 4_000, "answer": 2_000}
# Input upper bounds per call, uncached: prompt + dictionary (~3k) + earlier attempts / 50 result rows.
MAX_INPUT = {"route": 1_200, "classify": 1_500, "generate": 12_000, "answer": 8_000}
SQL_ATTEMPTS = 3


def estimate_question_usd(model: str) -> float:
    """Worst case reserved against the daily cap: router + classify + 3 SQL attempts + answer."""
    calls = {"route": 1, "classify": 1, "generate": SQL_ATTEMPTS, "answer": 1}
    return cost_usd(model, Usage(
        input_tokens=sum(MAX_INPUT[k] * n for k, n in calls.items()),
        output_tokens=sum(MAX_TOKENS[k] * n for k, n in calls.items()),
    ))


class _Route(BaseModel):
    agente: RouteChoice


class _Scope(BaseModel):
    in_scope: bool
    reason: str


class _Sql(BaseModel):
    sql: str


class _Answer(BaseModel):
    text: str
    answers_question: bool


class LLMRefused(Exception):
    pass


class ClaudeLLM:
    def __init__(self, model: str = "claude-haiku-5-5", client=None, effort: str = "low"):
        import anthropic

        if model not in PRICES:
            raise KeyError(f"no price for {model}")
        self.model = model
        self.effort = effort
        self.client = client or anthropic.Anthropic()

    def _call(self, system: list[dict], user: str, schema: type[BaseModel], max_tokens: int):
        resp = self.client.messages.parse(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_format=schema,
            output_config={"effort": self.effort},
        )
        u = resp.usage
        usage = Usage(
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_read_tokens=u.cache_read_input_tokens or 0,
            cache_write_tokens=u.cache_creation_input_tokens or 0,
        )
        usage.cost_usd = cost_usd(self.model, usage)
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            raise LLMRefused(f"model returned no usable output (stop_reason={resp.stop_reason})")
        return resp.parsed_output, usage

    def route(self, question: str) -> tuple[RouteChoice, Usage]:
        out, usage = self._call(
            [{"type": "text", "text": prompts.ROUTE}],
            f"<pergunta>{question}</pergunta>",
            _Route,
            max_tokens=MAX_TOKENS["route"],
        )
        return out.agente, usage

    def classify(self, question: str, prompt: str = prompts.CLASSIFY) -> tuple[bool, str, Usage]:
        out, usage = self._call(
            [{"type": "text", "text": prompt}],
            f"<pergunta>{question}</pergunta>",
            _Scope,
            max_tokens=MAX_TOKENS["classify"],
        )
        return out.in_scope, out.reason, usage

    def generate_sql(
        self,
        question: str,
        schema: str,
        previous: list[tuple[str, str]],
        prompt: str = prompts.GENERATE,
    ) -> tuple[str, Usage]:
        system = [
            {"type": "text", "text": prompt},
            # the dictionary is the large stable block: cache it across questions
            {"type": "text", "text": schema, "cache_control": {"type": "ephemeral"}},
        ]
        user = f"<pergunta>{question}</pergunta>"
        for i, (sql, err) in enumerate(previous, 1):
            user += f"\n\n<tentativa n={i}>\n<sql>{sql}</sql>\n<erro>{err}</erro>\n</tentativa>"
        out, usage = self._call(system, user, _Sql, max_tokens=MAX_TOKENS["generate"])
        return out.sql, usage

    def answer(
        self,
        question: str,
        sql: str,
        result: QueryResult,
        context: str = "",
        prompt: str = prompts.ANSWER,
    ) -> tuple[str, bool, Usage]:
        rows = [[str(v) for v in r] for r in result.rows[:50]]
        user = (
            f"<contexto>{context}</contexto>\n<pergunta>{question}</pergunta>\n<sql>{sql}</sql>\n"
            f"<colunas>{json.dumps(result.columns, ensure_ascii=False)}</colunas>\n"
            f"<linhas total_mostradas={len(result.rows)} cortado={str(result.truncated).lower()}>"
            f"{json.dumps(rows, ensure_ascii=False)}</linhas>"
        )
        out, usage = self._call([{"type": "text", "text": prompt}], user, _Answer, max_tokens=MAX_TOKENS["answer"])
        return out.text, out.answers_question, usage
