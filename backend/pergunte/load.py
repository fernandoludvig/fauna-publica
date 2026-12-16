"""Download the monthly federal spending files and load them into DuckDB.

Source: Portal da Transparência (CGU), "Despesas — execução", one ZIP per month.
Only the download server is used; the portal pages sit behind a bot check.
"""

import argparse
import csv
import io
import time
import zipfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb
import httpx

URL = "https://dadosabertos-download.cgu.gov.br/PortalDaTransparencia/saida/despesas-execucao/{ano_mes}_Despesas.zip"

COLUMNS: list[tuple[str, str]] = [
    ("Ano e mês do lançamento", "mes"),
    ("Código Órgão Superior", "cod_orgao_superior"),
    ("Nome Órgão Superior", "orgao_superior"),
    ("Código Órgão Subordinado", "cod_orgao_subordinado"),
    ("Nome Órgão Subordinado", "orgao_subordinado"),
    ("Código Unidade Gestora", "cod_unidade_gestora"),
    ("Nome Unidade Gestora", "unidade_gestora"),
    ("Código Gestão", "cod_gestao"),
    ("Nome Gestão", "gestao"),
    ("Código Unidade Orçamentária", "cod_unidade_orcamentaria"),
    ("Nome Unidade Orçamentária", "unidade_orcamentaria"),
    ("Código Função", "cod_funcao"),
    ("Nome Função", "funcao"),
    ("Código Subfução", "cod_subfuncao"),  # sic: the source header has this typo
    ("Nome Subfunção", "subfuncao"),
    ("Código Programa Orçamentário", "cod_programa"),
    ("Nome Programa Orçamentário", "programa"),
    ("Código Ação", "cod_acao"),
    ("Nome Ação", "acao"),
    ("Código Plano Orçamentário", "cod_plano_orcamentario"),
    ("Plano Orçamentário", "plano_orcamentario"),
    ("Código Programa Governo", "cod_programa_governo"),
    ("Nome Programa Governo", "programa_governo"),
    ("UF", "uf"),
    ("Município", "municipio"),
    ("Código Subtítulo", "cod_subtitulo"),
    ("Nome Subtítulo", "subtitulo"),
    ("Código Localizador", "cod_localizador"),
    ("Nome Localizador", "localizador"),
    ("Sigla Localizador", "sigla_localizador"),
    ("Descrição Complementar Localizador", "desc_localizador"),
    ("Código Autor Emenda", "cod_autor_emenda"),
    ("Nome Autor Emenda", "autor_emenda"),
    ("Código Categoria Econômica", "cod_categoria_economica"),
    ("Nome Categoria Econômica", "categoria_economica"),
    ("Código Grupo de Despesa", "cod_grupo_despesa"),
    ("Nome Grupo de Despesa", "grupo_despesa"),
    ("Código Elemento de Despesa", "cod_elemento_despesa"),
    ("Nome Elemento de Despesa", "elemento_despesa"),
    ("Código Modalidade da Despesa", "cod_modalidade"),
    ("Modalidade da Despesa", "modalidade"),
    ("Valor Empenhado (R$)", "valor_empenhado"),
    ("Valor Liquidado (R$)", "valor_liquidado"),
    ("Valor Pago (R$)", "valor_pago"),
    ("Valor Restos a Pagar Inscritos (R$)", "rp_inscritos"),
    ("Valor Restos a Pagar Cancelado (R$)", "rp_cancelados"),
    ("Valor Restos a Pagar Pagos (R$)", "rp_pagos"),
]

VALUE_COLUMNS = {"valor_empenhado", "valor_liquidado", "valor_pago", "rp_inscritos", "rp_cancelados", "rp_pagos"}


def parse_valor(s: str) -> Decimal:
    s = s.strip()
    if not s:
        return Decimal("0")
    return Decimal(s.replace(".", "").replace(",", "."))


def parse_mes(s: str) -> date:
    ano, mes = s.strip().split("/")
    return date(int(ano), int(mes), 1)


def _ddl() -> str:
    cols = []
    for _, name in COLUMNS:
        if name == "mes":
            cols.append("mes DATE")
        elif name in VALUE_COLUMNS:
            cols.append(f"{name} DECIMAL(18,2)")
        else:
            cols.append(f"{name} VARCHAR")
    return f"CREATE TABLE IF NOT EXISTS despesas ({', '.join(cols)})"


def ensure_tables(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(_ddl())
    con.execute("CREATE TABLE IF NOT EXISTS carga (mes DATE PRIMARY KEY, baixado_em TIMESTAMP)")


def _select_sql() -> str:
    """Cast the all-VARCHAR CSV columns in SQL: decimal comma, AAAA/MM months."""
    exprs = []
    for i, (_, name) in enumerate(COLUMNS):
        col = f"column{i:02d}"
        if name == "mes":
            exprs.append(f"make_date(CAST(split_part({col}, '/', 1) AS INT), CAST(split_part({col}, '/', 2) AS INT), 1)")
        elif name in VALUE_COLUMNS:
            exprs.append(f"CAST(coalesce(nullif(replace(replace({col}, '.', ''), ',', '.'), ''), '0') AS DECIMAL(18,2))")
        else:
            exprs.append(f"coalesce({col}, '')")
    return ", ".join(f"{e} AS {name}" for e, (_, name) in zip(exprs, COLUMNS))


def load_csv(con: duckdb.DuckDBPyConnection, path: Path) -> int:
    """Replace the month(s) in `path` with its rows. Re-running never duplicates."""
    ensure_tables(con)
    reader = (
        "read_csv($path, delim=';', quote='\"', header=false, skip=1, encoding='latin-1', "
        f"all_varchar=true, names=[{', '.join(repr(f'column{i:02d}') for i in range(len(COLUMNS)))}])"
    )
    with Path(path).open(encoding="latin-1", newline="") as f:
        header = next(csv.reader(f, delimiter=";"))
    if header != [orig for orig, _ in COLUMNS]:
        raise ValueError("unexpected CSV header; the source format changed")
    con.execute("BEGIN")
    try:
        con.execute(f"CREATE TEMP TABLE _novo AS SELECT {_select_sql()} FROM {reader}", {"path": str(path)})
        months = [r[0] for r in con.execute("SELECT DISTINCT mes FROM _novo").fetchall()]
        n = con.execute("SELECT count(*) FROM _novo").fetchone()[0]
        con.execute("DELETE FROM despesas WHERE mes IN (SELECT DISTINCT mes FROM _novo)")
        con.execute("INSERT INTO despesas SELECT * FROM _novo")
        now = datetime.now()
        for m in months:
            con.execute("INSERT OR REPLACE INTO carga VALUES (?, ?)", [m, now])
        con.execute("DROP TABLE _novo")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return n


class Blocked(Exception):
    pass


def download_month(ano_mes: str, dest: Path) -> Path | None:
    """Download and unzip one month. Returns the CSV path, or None if the month does not exist."""
    url = URL.format(ano_mes=ano_mes)
    with httpx.Client(follow_redirects=True, timeout=120, headers={"User-Agent": "pergunte-ao-orcamento/0.1"}) as client:
        resp = client.get(url)
    if resp.status_code == 404:
        return None
    if resp.status_code in (403, 405, 429):
        # the bucket answers 403 for a month not published yet, and 403/405 when it blocks a burst
        raise Blocked(f"{ano_mes}: server answered {resp.status_code} (not published yet, or blocking a burst of downloads)")
    resp.raise_for_status()
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
        names = [n for n in z.namelist() if n.endswith(".csv")]
        if len(names) != 1:
            raise ValueError(f"expected one CSV in {ano_mes}, got {names}")
        # extract by name only; never trust paths inside the archive
        target = dest / Path(names[0]).name
        target.write_bytes(z.read(names[0]))
    return target


def _months_from(desde: str):
    ano, mes = map(int, desde.split("-"))
    while True:
        yield f"{ano:04d}{mes:02d}"
        mes += 1
        if mes == 13:
            ano, mes = ano + 1, 1


def _has_carga(con) -> bool:
    return bool(con.execute("SELECT count(*) FROM information_schema.tables WHERE table_name = 'carga'").fetchone()[0])


def main() -> None:
    p = argparse.ArgumentParser(description="Load federal spending into DuckDB")
    p.add_argument("--db", type=Path, default=Path("data/orcamento.duckdb"))
    p.add_argument("--desde", default="2023-01")
    p.add_argument("--tmp", type=Path, default=Path("data/raw"))
    p.add_argument("--recarregar", action="store_true", help="download months already loaded again")
    p.add_argument("--pause", type=float, default=5.0, help="seconds between downloads; the server blocks bursts")
    args = p.parse_args()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(args.db))
    today = date.today()
    loaded = {m.strftime("%Y%m") for (m,) in con.execute("SELECT mes FROM carga").fetchall()} if _has_carga(con) else set()
    for ano_mes in _months_from(args.desde):
        if ano_mes in loaded and not args.recarregar:
            continue
        if (int(ano_mes[:4]), int(ano_mes[4:])) > (today.year, today.month):
            break
        try:
            csv_path = download_month(ano_mes, args.tmp)
        except Blocked as e:
            print(e)
            break
        if csv_path is None:
            print(f"{ano_mes}: not published yet, stopping")
            break
        n = load_csv(con, csv_path)
        csv_path.unlink()
        print(f"{ano_mes}: {n} rows")
        time.sleep(args.pause)
    con.close()


if __name__ == "__main__":
    main()
