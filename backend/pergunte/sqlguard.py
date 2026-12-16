"""The only door between model-written SQL and the database.

A query passes when it is a single read over the `despesas` table. Everything
else is rejected before it reaches DuckDB, and what does reach it runs on a
read-only connection with a row cap and a timeout.
"""

import os
import threading
from dataclasses import dataclass
from pathlib import Path

import duckdb
import sqlglot
from sqlglot import exp

ALLOWED_TABLE = "despesas"
DEFAULT_ALLOWED_TABLES: frozenset[str] = frozenset({ALLOWED_TABLE})
BLOCKED_FUNCTION_PREFIXES = ("read_", "glob", "sniff_", "parquet_", "query", "duckdb_", "pragma_", "getenv", "current_setting", "load", "install")


class SqlRejected(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool


def _always_true(node: exp.Expression) -> bool:
    if isinstance(node, exp.Boolean):
        return node.this is True
    if isinstance(node, exp.EQ) and isinstance(node.left, exp.Literal) and isinstance(node.right, exp.Literal):
        return node.left.this == node.right.this
    return False


def _check(tree: exp.Expression, allowed_tables: frozenset[str]) -> None:
    if not isinstance(tree, (exp.Select, exp.SetOperation)):
        raise SqlRejected(f"only SELECT is allowed, got {type(tree).__name__}")
    for node in tree.walk():
        # SUMMARIZE/DESCRIBE take a path or query as a literal, invisible to the table checks below
        if isinstance(node, (exp.Summarize, exp.Describe, exp.Command, exp.Pragma)):
            raise SqlRejected(f"{type(node).__name__} is not allowed")
    for node in tree.find_all(exp.Or):
        for side in (node.left, node.right):
            side = side.unnest() if isinstance(side, exp.Paren) else side
            if _always_true(side):
                raise SqlRejected("a filter that is always true (OR TRUE / OR 1 = 1) is not allowed")
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    allowed = {t.lower() for t in allowed_tables}
    for table in tree.find_all(exp.Table):
        if table.args.get("db") or table.args.get("catalog"):
            raise SqlRejected("qualified table names are not allowed")
        if not isinstance(table.this, exp.Identifier) or table.this.quoted and "." in table.name:
            raise SqlRejected(f"only allowed tables can be read: {', '.join(sorted(allowed))}")
        name = table.name.lower()
        if name not in allowed and name not in cte_names:
            raise SqlRejected(f"table not allowed: {table.name}")
    for func in tree.find_all(exp.Func):
        name = (func.sql_name() if not isinstance(func, exp.Anonymous) else func.name).lower()
        if name.startswith(BLOCKED_FUNCTION_PREFIXES):
            raise SqlRejected(f"function not allowed: {name}")


def validate_sql(sql: str, max_rows: int = 1000, allowed_tables: frozenset[str] = DEFAULT_ALLOWED_TABLES) -> str:
    try:
        trees = [t for t in sqlglot.parse(sql, read="duckdb") if t is not None]
    except sqlglot.errors.ParseError as e:
        raise SqlRejected(f"could not parse SQL: {e}") from e
    if len(trees) != 1:
        raise SqlRejected("exactly one statement is required")
    tree = trees[0]
    _check(tree, allowed_tables)

    limit = tree.args.get("limit")
    current = None
    if limit is not None and isinstance(limit.expression, exp.Literal) and limit.expression.is_int:
        current = int(limit.expression.this)
    if current is None or current > max_rows:
        tree = tree.limit(max_rows) if isinstance(tree, exp.Select) else exp.select("*").from_(tree.subquery("q")).limit(max_rows)
    return tree.sql(dialect="duckdb")


def connect_read_only(db_path: Path) -> duckdb.DuckDBPyConnection:
    """Second wall behind validate_sql: no files, no network, no extensions, settings locked."""
    return duckdb.connect(
        str(db_path),
        read_only=True,
        config={
            "enable_external_access": False,
            "autoload_known_extensions": False,
            "autoinstall_known_extensions": False,
            "lock_configuration": True,
            # the free host has 512 MB for everything; DuckDB spills to disk past this
            "memory_limit": os.environ.get("DUCKDB_MEMORY_LIMIT", "256MB"),
            "threads": int(os.environ.get("DUCKDB_THREADS", "2")),
        },
    )


def run_query(
    sql: str,
    db_path: Path,
    timeout_s: float = 10.0,
    max_rows: int = 1000,
    allowed_tables: frozenset[str] = DEFAULT_ALLOWED_TABLES,
) -> QueryResult:
    safe = validate_sql(sql, max_rows=max_rows + 1, allowed_tables=allowed_tables)  # one extra row tells us whether we truncated
    con = connect_read_only(db_path)
    timer = threading.Timer(timeout_s, con.interrupt)
    timer.start()
    try:
        cur = con.execute(safe)
        columns = [d[0] for d in cur.description]
        rows = cur.fetchall()
    except duckdb.InterruptException as e:
        raise TimeoutError(f"query exceeded {timeout_s}s") from e
    finally:
        timer.cancel()
        con.close()
    return QueryResult(columns=columns, rows=rows[:max_rows], truncated=len(rows) > max_rows)
