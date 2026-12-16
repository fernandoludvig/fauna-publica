import pytest

from pergunte.sqlguard import SqlRejected, run_query, validate_sql

REJECTED = [
    "INSERT INTO despesas (uf) VALUES ('SC')",
    "DELETE FROM despesas",
    "DROP TABLE despesas",
    "SELECT 1; SELECT 2",
    "SELECT * FROM carga",
    "SELECT * FROM read_csv('x.csv')",
    "SELECT * FROM read_parquet('x.parquet')",
    "ATTACH 'x.duckdb'",
    "COPY despesas TO 'x.csv'",
    "PRAGMA database_list",
    "SELECT * FROM 'arquivo.csv'",
    "SELECT * FROM glob('*')",
    "UPDATE despesas SET uf = 'X'",
    "",
    "SELECT getenv('ANTHROPIC_API_KEY')",
    "SELECT current_setting('home_directory')",
    "SELECT * FROM despesas UNION SELECT * FROM carga",
]


@pytest.mark.parametrize("sql", REJECTED)
def test_rejects_unsafe(sql):
    with pytest.raises(SqlRejected):
        validate_sql(sql)


def test_accepts_cte_over_despesas():
    sql = "WITH t AS (SELECT uf, sum(valor_pago) v FROM despesas GROUP BY uf) SELECT * FROM t ORDER BY v DESC"
    assert "despesas" in validate_sql(sql)


def test_rejects_cte_reading_other_table():
    with pytest.raises(SqlRejected):
        validate_sql("WITH t AS (SELECT * FROM carga) SELECT * FROM t")


def test_limit_imposed():
    assert "LIMIT 1000" in validate_sql("SELECT mes FROM despesas")
    assert "LIMIT 5" in validate_sql("SELECT mes FROM despesas LIMIT 5")
    out = validate_sql("SELECT mes FROM despesas LIMIT 50000")
    assert "LIMIT 1000" in out and "50000" not in out


def test_run_query_returns_rows(db_path):
    r = run_query("SELECT count(*) AS n FROM despesas", db_path)
    assert r.columns == ["n"]
    assert r.rows == [(6,)]
    assert r.truncated is False


def test_run_query_truncates(big_db_path):
    r = run_query("SELECT mes FROM despesas", big_db_path)
    assert len(r.rows) == 1000
    assert r.truncated is True


def test_run_query_is_read_only(db_path):
    import duckdb

    con = duckdb.connect(str(db_path), read_only=True)
    con.close()
    with pytest.raises(SqlRejected):
        run_query("DELETE FROM despesas", db_path)


def test_timeout(big_db_path):
    with pytest.raises(TimeoutError):
        run_query("SELECT count(*) FROM despesas a, despesas b, despesas c, despesas d", big_db_path, timeout_s=0.5)


@pytest.mark.parametrize("sql", [
    "SELECT * FROM (SUMMARIZE 'x.csv')",
    "SUMMARIZE 'x.csv'",
    "SELECT * FROM (DESCRIBE SELECT 1)",
    "SELECT * FROM (SUMMARIZE 'https://example.com/x.csv')",
])
def test_rejects_summarize_and_describe(sql):
    with pytest.raises(SqlRejected):
        validate_sql(sql)


def test_connection_blocks_external_access_even_if_validation_is_bypassed(db_path, tmp_path):
    import duckdb

    from pergunte.sqlguard import connect_read_only

    secret = tmp_path / "secret.csv"
    secret.write_text("a\nsegredo\n")
    con = connect_read_only(db_path)
    try:
        with pytest.raises(duckdb.Error):
            con.execute(f"SELECT * FROM read_csv('{secret}')").fetchall()
        with pytest.raises(duckdb.Error):
            con.execute("SET enable_external_access = true")
        assert con.execute("SELECT count(*) FROM despesas").fetchone()[0] == 6
    finally:
        con.close()


@pytest.mark.parametrize("sql", [
    "SELECT acao FROM despesas WHERE mes >= DATE '2026-02-01' OR TRUE",
    "SELECT acao FROM despesas WHERE uf = 'SC' OR 1 = 1",
    "SELECT acao FROM despesas WHERE (uf = 'SC') OR (TRUE)",
])
def test_rejects_tautological_or(sql):
    # seen live: told the result was empty, the model added OR TRUE to get rows back
    with pytest.raises(SqlRejected):
        validate_sql(sql)


def test_accepts_legitimate_or():
    assert validate_sql("SELECT acao FROM despesas WHERE uf = 'SC' OR uf = 'PR'")


def test_connection_memory_is_capped(db_path, monkeypatch):
    # the free host has 512 MB of RAM for Python, the model client and DuckDB together
    from pergunte.sqlguard import connect_read_only

    monkeypatch.setenv("DUCKDB_MEMORY_LIMIT", "200MB")
    con = connect_read_only(db_path)
    try:
        limit = con.execute("SELECT current_setting('memory_limit')").fetchone()[0]
        assert limit.replace(" ", "").upper() in {"200.0MB", "190.7MIB", "200MB"}
    finally:
        con.close()


def test_allowed_tables_accepts_join_and_rejects_others():
    tables = frozenset({"obras", "paralisacoes"})
    sql = "SELECT o.id, p.justificativa FROM obras o JOIN paralisacoes p ON o.id = p.id_obra"
    out = validate_sql(sql, allowed_tables=tables)
    assert "obras" in out and "paralisacoes" in out
    with pytest.raises(SqlRejected):
        validate_sql("SELECT * FROM despesas", allowed_tables=tables)
    with pytest.raises(SqlRejected):
        validate_sql("SELECT * FROM obras JOIN despesas ON 1=1", allowed_tables=tables)


def test_run_query_respects_allowed_tables(tmp_path):
    import duckdb

    path = tmp_path / "obras.duckdb"
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE obras (id VARCHAR, situacao VARCHAR)")
    con.execute("INSERT INTO obras VALUES ('1', 'Paralisada')")
    con.close()

    r = run_query("SELECT count(*) AS n FROM obras", path, allowed_tables=frozenset({"obras"}))
    assert r.rows == [(1,)]
    with pytest.raises(SqlRejected):
        run_query("SELECT count(*) FROM obras", path)  # default only allows despesas

