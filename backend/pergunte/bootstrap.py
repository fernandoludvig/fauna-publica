"""Ship the database as Parquet: 232 MB of DuckDB does not fit in git, a zstd Parquet does fit in a release.

    python -m pergunte.bootstrap export --db data/orcamento.duckdb --out data/release
    python -m pergunte.bootstrap build  --db data/orcamento.duckdb --url <release base URL>
"""

import argparse
from pathlib import Path

import duckdb
import httpx

FILES = ("despesas.parquet", "carga.parquet")


def export_parquet(db_path: Path, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        paths = []
        for table, name in zip(("despesas", "carga"), FILES):
            path = out_dir / name
            con.execute(f"COPY (SELECT * FROM {table} ORDER BY mes) TO '{path}' (FORMAT parquet, COMPRESSION zstd)")
            paths.append(path)
    finally:
        con.close()
    return paths[0], paths[1]


def build_from_parquet(db_path: Path, despesas: Path, carga: Path) -> bool:
    """Create the database from the two files. Returns False, doing nothing, if it already exists."""
    if db_path.exists():
        return False
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = db_path.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = duckdb.connect(str(tmp))
    try:
        con.execute(f"CREATE TABLE despesas AS SELECT * FROM read_parquet('{despesas}')")
        con.execute(f"CREATE TABLE carga AS SELECT * FROM read_parquet('{carga}')")
    finally:
        con.close()
    tmp.rename(db_path)  # a half-built file never sits at the real path
    return True


def _download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream("GET", url, follow_redirects=True, timeout=300) as r:
        r.raise_for_status()
        with dest.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    return dest


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["export", "build"])
    p.add_argument("--db", type=Path, default=Path("data/orcamento.duckdb"))
    p.add_argument("--out", type=Path, default=Path("data/release"))
    p.add_argument("--url", help="base URL of the release assets")
    args = p.parse_args()
    if args.command == "export":
        for path in export_parquet(args.db, args.out):
            print(f"{path}: {path.stat().st_size / 1e6:.1f} MB")
        return
    if args.db.exists():
        print(f"{args.db} exists, nothing to do")
        return
    raw = args.db.parent / "raw"
    despesas, carga = (_download(f"{args.url.rstrip('/')}/{name}", raw / name) for name in FILES)
    build_from_parquet(args.db, despesas, carga)
    for f in (despesas, carga):
        f.unlink()
    print(f"built {args.db}")


if __name__ == "__main__":
    main()
