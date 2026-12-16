import duckdb

from pergunte.bootstrap import build_from_parquet, export_parquet


def test_round_trip_through_parquet(db_path, tmp_path):
    despesas, carga = export_parquet(db_path, tmp_path / "out")
    rebuilt = tmp_path / "rebuilt.duckdb"
    build_from_parquet(rebuilt, despesas, carga)

    a = duckdb.connect(str(db_path), read_only=True)
    b = duckdb.connect(str(rebuilt), read_only=True)
    q = "SELECT count(*), sum(valor_pago), min(mes), max(mes), typeof(any_value(valor_pago)) FROM despesas"
    assert a.execute(q).fetchone() == b.execute(q).fetchone()
    assert b.execute("SELECT count(*) FROM carga").fetchone()[0] == 1


def test_build_is_skipped_when_the_database_exists(db_path, tmp_path):
    despesas, carga = export_parquet(db_path, tmp_path / "out")
    target = tmp_path / "x.duckdb"
    assert build_from_parquet(target, despesas, carga) is True
    assert build_from_parquet(target, despesas, carga) is False
