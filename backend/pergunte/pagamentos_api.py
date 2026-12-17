"""Payments of the stalled works, one commitment at a time, from the Portal da Transparência API.

For each commitment (empenho) linked to a work in `empenhos_obra`: `documentos-relacionados` lists its payments,
and `empenhos-impactados` says how much of each payment went to this commitment (a payment can settle several).
Hundreds of API calls instead of ~18 GB of daily CGU files.

    PORTAL_TRANSPARENCIA_API_KEY=... uv run --env-file .env python -m pergunte.pagamentos_api --seed data_seed
"""

import argparse
import os
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Callable

import duckdb
import httpx

BASE = "https://api.portaldatransparencia.gov.br/api-de-dados/despesas"
GESTAO_PADRAO = "00001"  # Obrasgov has no gestão; the Tesouro one is the usual case. Misses are recorded, not guessed.

Get = Callable[[str], object]


def codigo_empenho(ug: str, numero: str, gestao: str = GESTAO_PADRAO) -> str:
    return f"{str(ug).zfill(6)}{gestao}{numero}"


def parse_valor_br(s: str | None) -> Decimal:
    s = (s or "").replace(" ", "")  # reversals come as "- 27.269,80"
    if not s or s == "-":
        return Decimal("0")
    return Decimal(s.replace(".", "").replace(",", "."))


def _parse_data(s: str) -> date:
    return datetime.strptime(s, "%d/%m/%Y").date()


def pagamentos_do_empenho(get: Get, codigo: str) -> list[tuple] | None:
    """[(data, codigo_pagamento, valor_pago, rp_pagos)] for this commitment, or None if the API doesn't know it."""
    if not get(f"documentos/{codigo}"):
        return None
    rows = []
    for doc in get(f"documentos-relacionados?codigoDocumento={codigo}&fase=1") or []:
        if doc.get("fase") != "Pagamento":
            continue
        for item in get(f"empenhos-impactados?codigoDocumento={doc['documento']}&fase=3&pagina=1") or []:
            if item.get("empenho") == codigo:
                rows.append((
                    _parse_data(doc["data"]),
                    doc["documento"],
                    parse_valor_br(item.get("valorPago")),
                    parse_valor_br(item.get("valorRestoPago")),
                ))
    return rows


def ensure_tables(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        "CREATE TABLE IF NOT EXISTS pagamentos_obra (ug VARCHAR, numero VARCHAR, data_pagamento DATE, "
        "codigo_pagamento VARCHAR, valor_pago DECIMAL(18,2), rp_pagos DECIMAL(18,2))"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS empenhos_portal "
        "(ug VARCHAR, numero VARCHAR, encontrado BOOLEAN, consultado_em TIMESTAMP, gestao VARCHAR)"
    )


def load(
    con: duckdb.DuckDBPyConnection,
    get: Get,
    pause_s: float = 0.7,
    gestoes: dict[str, list[str]] | None = None,
    retry_misses: bool = False,
) -> dict:
    """Query every commitment not yet in empenhos_portal; safe to rerun after an interruption.

    `gestoes`: the gestões each UG uses (from the spending table), tried after 00001, because universities and
    federal institutes run their own. `retry_misses`: query again the commitments not found before.
    """
    ensure_tables(con)
    if retry_misses:
        con.execute("DELETE FROM empenhos_portal WHERE NOT encontrado")
    pending = con.execute(
        "SELECT DISTINCT e.ug, e.numero FROM empenhos_obra e "
        "LEFT JOIN empenhos_portal p ON p.ug = e.ug AND p.numero = e.numero WHERE p.ug IS NULL ORDER BY 1, 2"
    ).fetchall()
    stats = {"consultados": 0, "encontrados": 0, "pagamentos": 0}
    for ug, numero in pending:
        rows, gestao = None, None
        for g in dict.fromkeys([GESTAO_PADRAO, *(gestoes or {}).get(ug, [])]):
            rows = pagamentos_do_empenho(get, codigo_empenho(ug, numero, g))
            if rows is not None:
                gestao = g
                break
        con.execute("BEGIN")
        con.execute("DELETE FROM pagamentos_obra WHERE ug = ? AND numero = ?", [ug, numero])
        if rows:
            con.executemany(
                "INSERT INTO pagamentos_obra VALUES (?, ?, ?, ?, ?, ?)", [(ug, numero, *r) for r in rows]
            )
        con.execute("INSERT INTO empenhos_portal VALUES (?, ?, ?, ?, ?)", [ug, numero, rows is not None, datetime.now(), gestao])
        con.execute("COMMIT")
        stats["consultados"] += 1
        stats["encontrados"] += rows is not None
        stats["pagamentos"] += len(rows or [])
        if pause_s:
            time.sleep(pause_s)
    return stats


def http_get(
    api_key: str,
    client=None,
    max_retries: int = 6,
    sleep: Callable[[float], None] = time.sleep,
    min_interval_s: float = 0.85,
) -> Get:
    """GET a route of the API. Paced under its per-minute limit; waits out a block; errors never include the key."""
    client = client or httpx.Client(
        timeout=60, follow_redirects=False, headers={"User-Agent": "fauna-publica/0.1", "chave-api-dados": api_key}
    )
    last = [0.0]

    def get(rota: str):
        for tentativa in range(max_retries + 1):
            wait = min_interval_s - (time.monotonic() - last[0])
            if wait > 0:
                sleep(wait)
            last[0] = time.monotonic()
            r = client.get(f"{BASE}/{rota}")
            blocked = r.status_code in (301, 302, 303, 307) and "bloqueio" in (r.headers.get("location") or "")
            if (blocked or r.status_code in (429, 500, 502, 503, 504)) and tentativa < max_retries:
                sleep(90 * (tentativa + 1))  # the block lifts after a few minutes
                continue
            if r.status_code != 200:
                # the block's redirect carries the key in its URL: report only status and route
                raise RuntimeError(f"Portal API answered {r.status_code} for {rota.split('?')[0]}")
            return r.json() if r.content.strip() else None
        return None

    return get


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=Path, default=Path("data_seed"))
    p.add_argument("--state", type=Path, default=Path("data/pagamentos_api.duckdb"), help="progress, so a rerun resumes")
    p.add_argument("--pause", type=float, default=0.0, help="extra pause per commitment; requests are already paced")
    p.add_argument("--despesas", type=Path, default=Path("data/orcamento.duckdb"), help="Tuca's DB: UG -> gestões")
    p.add_argument("--retry-misses", action="store_true")
    args = p.parse_args()
    key = os.environ.get("PORTAL_TRANSPARENCIA_API_KEY")
    if not key:
        raise SystemExit("set PORTAL_TRANSPARENCIA_API_KEY")
    args.state.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(args.state))
    con.execute(f"CREATE OR REPLACE TABLE empenhos_obra AS SELECT * FROM '{args.seed / 'empenhos_obra.parquet'}'")
    gestoes: dict[str, list[str]] = {}
    if args.despesas.exists():
        tuca = duckdb.connect(str(args.despesas), read_only=True)
        for ug, g, _ in tuca.execute(
            "SELECT cod_unidade_gestora, cod_gestao, count(*) n FROM despesas GROUP BY 1, 2 ORDER BY 1, 3 DESC"
        ).fetchall():
            gestoes.setdefault(ug, []).append(g)
        tuca.close()
    stats = load(con, http_get(key), pause_s=args.pause, gestoes=gestoes, retry_misses=args.retry_misses)
    print(stats)
    for table in ("pagamentos_obra", "empenhos_portal"):
        con.execute(f"COPY {table} TO '{args.seed / (table + '.parquet')}' (FORMAT parquet, COMPRESSION zstd)")
    print(con.execute(
        "SELECT count(*) FILTER (WHERE encontrado), count(*) FROM empenhos_portal"
    ).fetchone(), "commitments found / queried")


if __name__ == "__main__":
    main()
