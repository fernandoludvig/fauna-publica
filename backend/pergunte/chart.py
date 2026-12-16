from datetime import date
from decimal import Decimal
from typing import Literal

Chart = Literal["number", "bar", "line", "table"]
MAX_BARS = 20


def _numeric(v) -> bool:
    return isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)


def choose_chart(columns: list[str], rows: list[tuple]) -> Chart:
    if not rows:
        return "table"
    if len(columns) == 1 and len(rows) == 1 and _numeric(rows[0][0]):
        return "number"
    if len(columns) == 2 and all(_numeric(r[1]) for r in rows):
        if all(isinstance(r[0], date) for r in rows):
            return "line"
        if all(isinstance(r[0], str) for r in rows) and len(rows) <= MAX_BARS:
            return "bar"
    return "table"
