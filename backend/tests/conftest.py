from pathlib import Path

import duckdb
import pytest

from pergunte.load import load_csv

FIXTURE = Path(__file__).parent / "fixtures" / "mini.csv"


@pytest.fixture
def db_path(tmp_path) -> Path:
    path = tmp_path / "test.duckdb"
    con = duckdb.connect(str(path))
    load_csv(con, FIXTURE)
    con.close()
    return path


@pytest.fixture
def big_db_path(tmp_path) -> Path:
    """2,000 rows: enough for truncation and a slow cross join."""
    path = tmp_path / "big.duckdb"
    con = duckdb.connect(str(path))
    load_csv(con, FIXTURE)
    con.execute("INSERT INTO despesas SELECT d.* FROM despesas d, range(333)")
    con.execute("DELETE FROM despesas WHERE rowid >= 2000")
    con.close()
    return path
