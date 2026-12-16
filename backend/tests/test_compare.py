from decimal import Decimal

from evals.compare import compare
from pergunte.sqlguard import QueryResult


def qr(columns, rows):
    return QueryResult(columns=columns, rows=rows, truncated=False)


EXPECTED = qr(["orgao", "total"], [("Saúde", Decimal("10.50")), ("Educação", Decimal("7.25"))])


def test_unordered_matches_in_any_order():
    got = qr(["o", "t"], [("Educação", 7.25), ("Saúde", 10.5)])
    assert compare(EXPECTED, got, ordered=False)


def test_ordered_requires_same_order():
    got = qr(["o", "t"], [("Educação", 7.25), ("Saúde", 10.5)])
    assert not compare(EXPECTED, got, ordered=True)


def test_numeric_tolerance():
    got = qr(["o", "t"], [("Saúde", 10.5000000001), ("Educação", 7.25)])
    assert compare(EXPECTED, got, ordered=True)


def test_swapped_columns_match():
    got = qr(["t", "o"], [(10.5, "Saúde"), (7.25, "Educação")])
    assert compare(EXPECTED, got, ordered=True)


def test_extra_row_fails():
    got = qr(["o", "t"], [("Saúde", 10.5), ("Educação", 7.25), ("Defesa", 1)])
    assert not compare(EXPECTED, got, ordered=False)


def test_extra_column_is_allowed():
    # an agent that adds min(mes)/max(mes) alongside the answer still answered it
    got = qr(["o", "t", "inicio"], [("Saúde", 10.5, "2023-01"), ("Educação", 7.25, "2023-01")])
    assert compare(EXPECTED, got, ordered=True)


def test_wrong_value_fails():
    got = qr(["o", "t"], [("Saúde", 99), ("Educação", 7.25)])
    assert not compare(EXPECTED, got, ordered=False)


def test_year_as_text_matches_year_as_number():
    expected = qr(["ano", "v"], [(2023, Decimal("1")), (2024, Decimal("2"))])
    got = qr(["ano", "v"], [("2023", 1.0), ("2024", 2.0)])
    assert compare(expected, got, ordered=True)
