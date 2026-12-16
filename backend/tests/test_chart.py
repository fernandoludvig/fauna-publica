from datetime import date
from decimal import Decimal

from pergunte.chart import choose_chart


def test_single_number():
    assert choose_chart(["total"], [(Decimal("10"),)]) == "number"


def test_month_series_is_line():
    rows = [(date(2024, m, 1), Decimal(m)) for m in range(1, 13)]
    assert choose_chart(["mes", "total"], rows) == "line"


def test_small_ranking_is_bar():
    rows = [(f"orgao {i}", Decimal(i)) for i in range(20)]
    assert choose_chart(["orgao", "total"], rows) == "bar"


def test_long_ranking_is_table():
    rows = [(f"orgao {i}", Decimal(i)) for i in range(21)]
    assert choose_chart(["orgao", "total"], rows) == "table"


def test_three_columns_is_table():
    assert choose_chart(["a", "b", "c"], [("x", "y", Decimal(1))]) == "table"


def test_empty_is_table():
    assert choose_chart(["a"], []) == "table"
