"""Download CGU daily expense ZIPs and keep only payments and empenhos matching `empenhos_obra`.

Source: https://dadosabertos-download.cgu.gov.br/PortalDaTransparencia/saida/despesas/AAAAMMDD_Despesas.zip
Join key: `Código Empenho` = UG (6 digits) + gestão (5 digits) + número (`codigo[:6]`, `codigo[11:]`).
Resumable by day via `pagamentos_carga`; pauses between downloads and stops cleanly on 403/405/429.

    python -m pergunte.pagamentos_load --db data/orcamento.duckdb --desde 2023-01-01 --ate 2026-11-30
"""

import argparse
import csv
import io
import time
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import httpx

from pergunte.load import Blocked, parse_valor

URL = "https://dadosabertos-download.cgu.gov.br/PortalDaTransparencia/saida/despesas/{dia}_Despesas.zip"
USER_AGENT = "fauna-publica/0.1"


def parse_empenho_key(codigo: str) -> tuple[str, str]:
    """Slice CGU full `Código Empenho` (UG 6 + gestão 5 + número) into `(ug, numero)`."""
    s = codigo.strip()
    return s[:6], s[11:]


def _parse_br_date(s: str) -> date | None:
    s = s.strip()
    if not s:
        return None
    if "/" in s:
        parts = s.split("/")
        if len(parts) == 3:
            d, m, y = map(int, parts)
            return date(y, m, d)
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def ensure_tables(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS pagamentos_obra (
            ug VARCHAR,
            numero VARCHAR,
            data_pagamento DATE,
            codigo_pagamento VARCHAR,
            valor_pago DECIMAL(18,2),
            rp_pagos DECIMAL(18,2)
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS empenhos_cgu (
            ug VARCHAR,
            numero VARCHAR,
            data_emissao DATE,
            valor_empenho DECIMAL(18,2)
        )
        """
    )
    con.execute("CREATE TABLE IF NOT EXISTS pagamentos_carga (dia DATE PRIMARY KEY, baixado_em TIMESTAMP)")


def _load_keys(con: duckdb.DuckDBPyConnection) -> set[tuple[str, str]]:
    rows = con.execute("SELECT DISTINCT ug, numero FROM empenhos_obra WHERE coalesce(ug, '') <> '' AND coalesce(numero, '') <> ''").fetchall()
    return {(str(ug).strip().zfill(6), str(num).strip()) for ug, num in rows}


def _iter_days(desde: date, ate: date):
    cur = desde
    while cur <= ate:
        yield cur
        cur += timedelta(days=1)


def _extract_day_rows(zip_bytes: bytes, day: date, keys: set[tuple[str, str]]) -> tuple[list[tuple], list[tuple]]:
    pag_rows: list[tuple] = []
    emp_rows: list[tuple] = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        for name in z.namelist():
            low = Path(name).name.lower()
            if not low.endswith(".csv"):
                continue
            if "pagamento_empenhosimpactados" in low:
                with z.open(name) as raw:
                    reader = csv.DictReader(io.TextIOWrapper(raw, encoding="latin-1", newline=""), delimiter=";")
                    for row in reader:
                        codigo = (row.get("Código Empenho") or "").strip()
                        if len(codigo) <= 11:
                            continue
                        key = parse_empenho_key(codigo)
                        if key not in keys:
                            continue
                        pag_rows.append(
                            (
                                key[0],
                                key[1],
                                day,
                                (row.get("Código Pagamento") or "").strip(),
                                parse_valor(row.get("Valor Pago (R$)") or "0"),
                                parse_valor(row.get("Valor Restos a Pagar Pagos (R$)") or "0"),
                            )
                        )
            elif low.endswith("_despesas_empenho.csv"):
                with z.open(name) as raw:
                    reader = csv.DictReader(io.TextIOWrapper(raw, encoding="latin-1", newline=""), delimiter=";")
                    for row in reader:
                        codigo = (row.get("Código Empenho") or "").strip()
                        if len(codigo) <= 11:
                            continue
                        key = parse_empenho_key(codigo)
                        if key not in keys:
                            continue
                        emp_rows.append(
                            (
                                key[0],
                                key[1],
                                _parse_br_date(row.get("Data Emissão") or ""),
                                parse_valor(row.get("Valor do Empenho Convertido pra R$") or "0"),
                            )
                        )
    return pag_rows, emp_rows


def _get_with_retry(client, url: str, *, max_retries: int = 3, retry_backoff_s: float = 5.0):
    """GET with polite retry ONLY on transport errors or HTTP 5xx (never on 403/405/429)."""
    for attempt in range(max_retries + 1):
        try:
            resp = client.get(url)
        except httpx.TransportError:
            if attempt >= max_retries:
                raise
            if retry_backoff_s > 0:
                time.sleep(retry_backoff_s * (2**attempt))
            continue
        if resp.status_code >= 500 and attempt < max_retries:
            if retry_backoff_s > 0:
                time.sleep(retry_backoff_s * (2**attempt))
            continue
        return resp
    raise RuntimeError("unreachable")


def load_pagamentos_period(
    con: duckdb.DuckDBPyConnection,
    *,
    desde: date,
    ate: date,
    client=None,
    pause_s: float = 5.0,
    recarregar: bool = False,
    max_retries: int = 3,
    retry_backoff_s: float = 5.0,
    progress: bool = False,
) -> dict[str, int]:
    """Download CGU daily ZIPs in `[desde, ate]`, filtering to `(ug, numero)` present in `empenhos_obra`."""
    ensure_tables(con)
    keys = _load_keys(con)
    loaded = {r[0] for r in con.execute("SELECT dia FROM pagamentos_carga").fetchall()}

    own_client = client is None
    if own_client:
        client = httpx.Client(follow_redirects=True, timeout=120, headers={"User-Agent": USER_AGENT})

    totals = {"dias": 0, "pagamentos": 0, "empenhos_cgu": 0}
    try:
        for day in _iter_days(desde, ate):
            if day in loaded and not recarregar:
                continue
            dia_str = day.strftime("%Y%m%d")
            resp = _get_with_retry(
                client,
                URL.format(dia=dia_str),
                max_retries=max_retries,
                retry_backoff_s=retry_backoff_s,
            )
            if resp.status_code == 404:
                con.execute("INSERT OR REPLACE INTO pagamentos_carga VALUES (?, ?)", [day, datetime.now()])
                continue
            if resp.status_code in (403, 405, 429):
                raise Blocked(f"{dia_str}: server answered {resp.status_code} (not published yet, or blocking a burst)")
            resp.raise_for_status()

            pag_rows, emp_rows = _extract_day_rows(resp.content, day, keys)
            con.execute("BEGIN")
            try:
                con.execute("DELETE FROM pagamentos_obra WHERE data_pagamento = ?", [day])
                if pag_rows:
                    con.executemany("INSERT INTO pagamentos_obra VALUES (?, ?, ?, ?, ?, ?)", pag_rows)
                if emp_rows:
                    for ug, num, dt_em, val in emp_rows:
                        con.execute("DELETE FROM empenhos_cgu WHERE ug = ? AND numero = ?", [ug, num])
                        con.execute("INSERT INTO empenhos_cgu VALUES (?, ?, ?, ?)", [ug, num, dt_em, val])
                con.execute("INSERT OR REPLACE INTO pagamentos_carga VALUES (?, ?)", [day, datetime.now()])
                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise

            totals["dias"] += 1
            totals["pagamentos"] += len(pag_rows)
            totals["empenhos_cgu"] += len(emp_rows)
            if progress and (totals["dias"] == 1 or totals["dias"] % 25 == 0):
                print(
                    f"  {day.isoformat()}: {totals['dias']} days, {totals['pagamentos']:,} payments, {totals['empenhos_cgu']:,} empenhos_cgu",
                    flush=True,
                )
            if pause_s > 0:
                time.sleep(pause_s)
    finally:
        if own_client:
            client.close()
    return totals


def main() -> None:
    p = argparse.ArgumentParser(description="Load CGU daily payments matching federal public works empenhos")
    p.add_argument("--db", type=Path, default=Path("data/orcamento.duckdb"))
    p.add_argument("--desde", default="2023-01-01")
    p.add_argument("--ate", default="2026-11-30")
    p.add_argument("--pause", type=float, default=5.0, help="seconds between daily ZIP downloads")
    p.add_argument("--recarregar", action="store_true", help="re-download days already loaded")
    args = p.parse_args()

    con = duckdb.connect(str(args.db))
    try:
        try:
            stats = load_pagamentos_period(
                con,
                desde=date.fromisoformat(args.desde),
                ate=date.fromisoformat(args.ate),
                pause_s=args.pause,
                recarregar=args.recarregar,
                progress=True,
            )
            print(f"done: {stats['dias']} days, {stats['pagamentos']} payments, {stats['empenhos_cgu']} empenhos_cgu")
        except Blocked as e:
            print(f"stopped safely (resume by re-running the same command): {e}")
    finally:
        con.close()


if __name__ == "__main__":
    main()
