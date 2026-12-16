"""The model boundary: a small protocol the graph depends on, so tests run without the API."""

from dataclasses import dataclass
from typing import Protocol

from pergunte.sqlguard import QueryResult


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cost_usd: float = 0.0


class LLM(Protocol):
    def classify(self, question: str) -> tuple[bool, str, Usage]: ...

    def generate_sql(self, question: str, schema: str, previous: list[tuple[str, str]]) -> tuple[str, Usage]: ...

    def answer(self, question: str, sql: str, result: QueryResult) -> tuple[str, Usage]: ...
