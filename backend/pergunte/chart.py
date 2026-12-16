from datetime import date
from decimal import Decimal
from typing import Literal

Chart = Literal["number", "bar", "line", "table"]
MAX_BARS = 20
PERIOD_COLUMNS = {"inicio", "fim"}  # the prompt adds these when the question names no period


def _numeric(v) -> bool:
    return isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)


def choose_chart(columns: list[str], rows: list[tuple]) -> Chart:
    if not rows:
        return "table"
    keep = [i for i, c in enumerate(columns) if c.lower() not in PERIOD_COLUMNS]
    rows = [tuple(r[i] for i in keep) for r in rows]
    numeric = [i for i in range(len(keep)) if all(_numeric(r[i]) for r in rows)]
    if len(rows) == 1 and len(numeric) == 1 and len(keep) <= 2:
        return "number"
    if len(keep) == 2 and numeric == [1]:
        if all(isinstance(r[0], date) for r in rows):
            return "line"
        if all(isinstance(r[0], str) for r in rows) and len(rows) <= MAX_BARS:
            return "bar"
    return "table"
