"""Ship the database as Parquet: DuckDB files do not fit in git, zstd Parquets fit in a GitHub release.

    python -m pergunte.bootstrap export --db data/orcamento.duckdb --out data/release
    python -m pergunte.bootstrap build  --db data/orcamento.duckdb --url <release base URL>
"""

import argparse
from pathlib import Path

import duckdb
import httpx

CORE_TABLES = ("despesas", "carga")
ONCA_TABLES = (
    "obras",
    "obras_municipios",
    "paralisacoes",
    "motivos_obra",
    "execucao_fisica",
    "empenhos_obra",
    "pagamentos_obra",
    "empenhos_portal",
    "obras_carga",
)
ALL_TABLES = (*CORE_TABLES, *ONCA_TABLES)
FILES = tuple(f"{t}.parquet" for t in ALL_TABLES)

# One row per work with payments: totals need no double join, which the model once fanned out 100x.
PAGAMENTOS_POR_OBRA_SQL = """
CREATE TABLE pagamentos_por_obra AS
SELECT e.id_obra,
       sum(p.valor_pago + p.rp_pagos) AS total_pago,
       count(*) AS n_pagamentos,
       min(p.data_pagamento) AS primeiro_pagamento,
       max(p.data_pagamento) AS ultimo_pagamento
FROM (SELECT DISTINCT id_obra, ug, numero FROM empenhos_obra) e
JOIN pagamentos_obra p ON p.ug = e.ug AND p.numero = e.numero
GROUP BY e.id_obra
"""


def _existing_tables(con: duckdb.DuckDBPyConnection) -> set[str]:
    return {r[0].lower() for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}


def export_parquet(db_path: Path, out_dir: Path) -> tuple[Path, ...]:
    out_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        present = _existing_tables(con)
        paths: list[Path] = []
        for table in ALL_TABLES:
            if table not in present:
                continue
            path = out_dir / f"{table}.parquet"
            order = " ORDER BY mes" if table in CORE_TABLES else ""
            con.execute(f"COPY (SELECT * FROM {table}{order}) TO '{path}' (FORMAT parquet, COMPRESSION zstd)")
            paths.append(path)
    finally:
        con.close()
    return tuple(paths)


def build_from_parquet(db_path: Path, despesas: Path, carga: Path, extra: dict[str, Path] | None = None) -> bool:
    """Create the database from Parquet files. Returns False, doing nothing, if it already exists."""
    if db_path.exists():
        return False
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = db_path.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = duckdb.connect(str(tmp))
    try:
        con.execute(f"CREATE TABLE despesas AS SELECT * FROM read_parquet('{despesas}')")
        con.execute(f"CREATE TABLE carga AS SELECT * FROM read_parquet('{carga}')")
        for table, path in (extra or {}).items():
            con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_parquet('{path}')")
        if {"empenhos_obra", "pagamentos_obra"} <= set(extra or {}):
            con.execute(PAGAMENTOS_POR_OBRA_SQL)
    finally:
        con.close()
    tmp.rename(db_path)  # a half-built file never sits at the real path
    return True


def build_from_dir(db_path: Path, parquet_dir: Path) -> bool:
    """Create the database from all known Parquet files found inside `parquet_dir`."""
    despesas = parquet_dir / "despesas.parquet"
    carga = parquet_dir / "carga.parquet"
    extra = {t: parquet_dir / f"{t}.parquet" for t in ONCA_TABLES if (parquet_dir / f"{t}.parquet").exists()}
    return build_from_parquet(db_path, despesas, carga, extra=extra)


def _download(url: str, dest: Path, *, optional: bool = False) -> Path | None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream("GET", url, follow_redirects=True, timeout=300) as r:
        if optional and r.status_code == 404:
            return None
        r.raise_for_status()
        with dest.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    return dest


def build_from_release(
    db_path: Path,
    url: str,
    extra_dir: Path | None = None,
    *,
    download_fn=_download,
) -> bool:
    """Download core Parquet files from `url` and optional Onça tables from `url` or `extra_dir`."""
    if db_path.exists():
        return False
    raw = db_path.parent / "raw"
    base = url.rstrip("/")
    downloaded: list[Path] = []
    despesas = download_fn(f"{base}/despesas.parquet", raw / "despesas.parquet")
    carga = download_fn(f"{base}/carga.parquet", raw / "carga.parquet")
    assert despesas is not None and carga is not None
    downloaded.extend([despesas, carga])
    extra: dict[str, Path] = {}
    for table in ONCA_TABLES:
        path = download_fn(f"{base}/{table}.parquet", raw / f"{table}.parquet", optional=True)
        if path is not None:
            extra[table] = path
            downloaded.append(path)
        elif extra_dir is not None:
            local_path = extra_dir / f"{table}.parquet"
            if local_path.exists():
                extra[table] = local_path
    build_from_parquet(db_path, despesas, carga, extra=extra)
    for f in downloaded:
        f.unlink(missing_ok=True)
    return True


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["export", "build"])
    p.add_argument("--db", type=Path, default=Path("data/orcamento.duckdb"))
    p.add_argument("--out", type=Path, default=Path("data/release"))
    p.add_argument("--url", help="base URL of the release assets")
    p.add_argument("--extra-dir", type=Path, default=None, help="local directory with fallback optional Parquet tables")
    args = p.parse_args()
    if args.command == "export":
        for path in export_parquet(args.db, args.out):
            print(f"{path}: {path.stat().st_size / 1e6:.1f} MB")
        return
    if not build_from_release(args.db, args.url, extra_dir=args.extra_dir):
        print(f"{args.db} exists, nothing to do")
        return
    con = duckdb.connect(str(args.db), read_only=True)
    try:
        n_tables = len(_existing_tables(con))
    finally:
        con.close()
    print(f"built {args.db} ({n_tables} tables)")


if __name__ == "__main__":
    main()
