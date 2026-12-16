import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb

from pergunte.load import COLUMNS, load_csv, parse_mes, parse_valor

FIXTURE = Path(__file__).parent / "fixtures" / "mini.csv"


def test_parse_valor():
    assert parse_valor("1.027,03") == Decimal("1027.03")
    assert parse_valor("-535,20") == Decimal("-535.20")
    assert parse_valor("") == Decimal("0")


def test_parse_mes():
    assert parse_mes("2024/11") == date(2024, 11, 1)


def test_load_csv_types_and_sign():
    con = duckdb.connect()
    assert load_csv(con, FIXTURE) == 6
    assert con.execute("SELECT count(*) FROM despesas").fetchone()[0] == 6
    assert con.execute("SELECT min(valor_pago) FROM despesas").fetchone()[0] < 0
    assert con.execute("SELECT typeof(valor_pago) FROM despesas LIMIT 1").fetchone()[0].startswith("DECIMAL")
    assert con.execute("SELECT DISTINCT mes FROM despesas").fetchall() == [(date(2024, 11, 1),)]
    assert con.execute("SELECT count(*) FROM despesas WHERE coalesce(uf, '') = ''").fetchone()[0] == 2


def test_load_csv_is_idempotent():
    con = duckdb.connect()
    load_csv(con, FIXTURE)
    load_csv(con, FIXTURE)
    assert con.execute("SELECT count(*) FROM despesas").fetchone()[0] == 6


def test_columns_match_header():
    with FIXTURE.open(encoding="latin-1") as f:
        header = next(csv.reader(f, delimiter=";"))
    assert [orig for orig, _ in COLUMNS] == header
    assert len(COLUMNS) == 47
