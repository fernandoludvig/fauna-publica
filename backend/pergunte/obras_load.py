"""Load federal public works data from the new Obrasgov public API into DuckDB.

Source: https://api-publica.obrasgov.gestao.gov.br/obras (no key, daily updates).
Pagination: `pagina` (1-based) and `tamanho_da_pagina` up to 100.
Downloads are resumable via JSONL checkpoints in `state_dir` and loaded atomically,
replacing the tables so re-running never duplicates rows.
"""

import argparse
import json
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb
import httpx

BASE_URL = "https://api-publica.obrasgov.gestao.gov.br/obras"
PAGE_SIZE = 100
USER_AGENT = "fauna-publica/0.1"

ENDPOINTS = (
    "projeto-investimento",
    "geometria",
    "historico-situacao-cancelada-paralisada",
    "execucao-fisica",
    "empenho",
)


def _parse_date(v) -> date | None:
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def _parse_decimal(v) -> Decimal:
    if v is None or v == "":
        return Decimal("0.00")
    if isinstance(v, Decimal):
        return v.quantize(Decimal("0.01"))
    try:
        return Decimal(str(v)).quantize(Decimal("0.01"))
    except Exception:
        return Decimal("0.00")


def _parse_float(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _parse_int(v) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _str(v) -> str:
    return "" if v is None else str(v).strip()


def _norm_ug(v) -> str:
    s = _str(v)
    return s.zfill(6) if s.isdigit() and len(s) <= 6 else s


def _flatten_obra(item: dict) -> tuple:
    eixos = item.get("eixos_tipos") or []
    first_eixo = eixos[0] if isinstance(eixos, list) and eixos else {}
    pins = item.get("pins") or []
    first_pin = pins[0] if isinstance(pins, list) and pins else {}
    invs = item.get("investimentos_previstos") or []
    valor_previsto = sum((_parse_decimal(inv.get("vl_investimento_previsto")) for inv in invs if isinstance(inv, dict)), Decimal("0.00"))
    return (
        _str(item.get("id_projeto_investimento")),
        _str(item.get("desc_nome")),
        _str(item.get("situacao")),
        _str(item.get("uf_principal")),
        _str(item.get("organizacao_resp")),
        _str(item.get("natureza_intervencao")),
        _str(item.get("especie_intervencao")),
        _str(first_eixo.get("eixo")),
        _str(first_eixo.get("tipo")),
        _str(first_eixo.get("subtipo")),
        _parse_date(item.get("dt_inicial_prevista")),
        _parse_date(item.get("dt_final_prevista")),
        _parse_date(item.get("dt_inicial_efetiva")),
        _parse_date(item.get("dt_final_efetiva")),
        valor_previsto,
        _parse_int(item.get("populacao_beneficiada")),
        _parse_float(first_pin.get("latitude")),
        _parse_float(first_pin.get("longitude")),
        _str(item.get("sistema_resp")),
    )


def _flatten_municipio(item: dict) -> tuple:
    return (
        _str(item.get("id_projeto_investimento")),
        _str(item.get("sg_uf")),
        _str(item.get("no_municipio")),
        _str(item.get("cod_ibge")),
    )


def _flatten_paralisacao(item: dict) -> tuple:
    return (
        _str(item.get("id_projeto_investimento")),
        _parse_date(item.get("data_historico_situacao_investimento") or item.get("data")),
        _str(item.get("descricao_historico_situacao_investimento") or item.get("situacao")),
        _str(item.get("justificativa_cancelada_paralisada") or item.get("justificativa")),
        _str(item.get("possui_tratativas_situacao_investimento") or item.get("tratativas")),
        _str(item.get("fase_tratativas_situacao_investimento") or item.get("fase_tratativas")),
    )


def _flatten_execucao(item: dict) -> tuple:
    return (
        _str(item.get("id_projeto_investimento")),
        _parse_float(item.get("percentual_execucao_fisica")),
        _parse_date(item.get("dt_atualizacao_execucao") or item.get("dt_cadastro_execucao")),
    )


def _flatten_empenho(item: dict) -> tuple:
    return (
        _str(item.get("id_projeto_investimento")),
        _norm_ug(item.get("ug_emitente")),
        _str(item.get("nr_empenho")),
        _str(item.get("natureza_despesa")),
        _parse_decimal(item.get("valor_empenho")),
        _str(item.get("codigo_autor_emenda")),
        _parse_date(item.get("data_emissao")),
    )


def _get_with_retry(
    client,
    url: str,
    *,
    params: dict | None = None,
    max_retries: int = 4,
    retry_backoff_s: float = 2.0,
):
    """GET with polite exponential backoff on transport errors or HTTP 5xx only."""
    for attempt in range(max_retries + 1):
        try:
            resp = client.get(url, params=params)
        except httpx.TransportError:
            if attempt >= max_retries:
                raise
            if retry_backoff_s > 0:
                time.sleep(retry_backoff_s * (2**attempt))
            continue
        status = getattr(resp, "status_code", 200)
        if status >= 500 and attempt < max_retries:
            if retry_backoff_s > 0:
                time.sleep(retry_backoff_s * (2**attempt))
            continue
        return resp
    raise RuntimeError("unreachable")


def _fetch_paginated(
    client,
    endpoint: str,
    state_dir: Path,
    *,
    base_url: str = BASE_URL,
    page_size: int = PAGE_SIZE,
    pause_s: float = 1.0,
    extra_params: dict | None = None,
    progress: bool = False,
    max_retries: int = 4,
    retry_backoff_s: float = 2.0,
) -> Path:
    """Download all pages of an endpoint into a JSONL checkpoint file, resuming if interrupted."""
    state_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = state_dir / f"{endpoint}.jsonl"
    meta_path = state_dir / f"{endpoint}.meta.json"

    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    if meta.get("extra_params") != extra_params:
        meta = {}
    if meta.get("complete") and jsonl_path.exists():
        if progress:
            print(f"  {endpoint}: already complete ({meta.get('total_pages')} pages)", flush=True)
        return jsonl_path

    start_page = int(meta.get("last_page", 0)) + 1
    total_pages = meta.get("total_pages")
    mode = "a" if start_page > 1 and jsonl_path.exists() else "w"
    if mode == "w":
        start_page = 1

    page = start_page
    with jsonl_path.open(mode, encoding="utf-8") as out:
        while total_pages is None or page <= total_pages:
            params = {"pagina": page, "tamanho_da_pagina": page_size, **(extra_params or {})}
            resp = _get_with_retry(
                client,
                f"{base_url.rstrip('/')}/{endpoint}",
                params=params,
                max_retries=max_retries,
                retry_backoff_s=retry_backoff_s,
            )
            resp.raise_for_status()
            payload = resp.json()
            items = payload.get("data") or []
            for item in items:
                out.write(json.dumps(item, ensure_ascii=False) + "\n")
            out.flush()
            total_pages = int(payload.get("total_pages") or page)
            complete = page >= total_pages or not items
            meta_path.write_text(
                json.dumps(
                    {
                        "last_page": page,
                        "total_pages": total_pages,
                        "complete": complete,
                        "extra_params": extra_params,
                    }
                ),
                encoding="utf-8",
            )
            if progress and (page == 1 or page % 50 == 0 or complete):
                print(f"  {endpoint}: page {page}/{total_pages}", flush=True)
            if complete:
                break
            page += 1
            if pause_s > 0:
                time.sleep(pause_s)
    return jsonl_path


def _fetch_by_obra_ids(
    client,
    endpoint: str,
    obra_ids: list[str],
    state_dir: Path,
    *,
    base_url: str = BASE_URL,
    page_size: int = PAGE_SIZE,
    pause_s: float = 1.0,
    progress: bool = False,
    max_retries: int = 4,
    retry_backoff_s: float = 2.0,
) -> Path:
    """Download an endpoint filtered by each `id_projeto_investimento`, resuming via JSONL checkpoints."""
    state_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = state_dir / f"{endpoint}.by_id.jsonl"
    meta_path = state_dir / f"{endpoint}.by_id.meta.json"

    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    done_ids: set[str] = set(meta.get("done_ids") or [])
    if meta.get("complete") and jsonl_path.exists() and set(obra_ids) <= done_ids:
        if progress:
            print(f"  {endpoint} (by_id): already complete ({len(obra_ids)} obras)", flush=True)
        return jsonl_path

    mode = "a" if done_ids and jsonl_path.exists() else "w"
    if mode == "w":
        done_ids = set()

    total = len(obra_ids)
    with jsonl_path.open(mode, encoding="utf-8") as out:
        for idx, obra_id in enumerate(obra_ids, 1):
            if obra_id in done_ids:
                continue
            page = 1
            total_pages: int | None = None
            while total_pages is None or page <= total_pages:
                params = {
                    "id_projeto_investimento": obra_id,
                    "pagina": page,
                    "tamanho_da_pagina": page_size,
                }
                resp = _get_with_retry(
                    client,
                    f"{base_url.rstrip('/')}/{endpoint}",
                    params=params,
                    max_retries=max_retries,
                    retry_backoff_s=retry_backoff_s,
                )
                resp.raise_for_status()
                payload = resp.json()
                items = payload.get("data") or []
                for item in items:
                    out.write(json.dumps(item, ensure_ascii=False) + "\n")
                out.flush()
                total_pages = int(payload.get("total_pages") or page)
                if page >= total_pages or not items:
                    break
                page += 1
                if pause_s > 0:
                    time.sleep(pause_s)
            done_ids.add(obra_id)
            complete = len(done_ids) >= total and set(obra_ids) <= done_ids
            meta_path.write_text(
                json.dumps({"done_ids": sorted(done_ids), "total": total, "complete": complete}),
                encoding="utf-8",
            )
            if progress and (idx == 1 or idx % 50 == 0 or idx == total):
                print(f"  {endpoint} (by_id): {idx}/{total} obras", flush=True)
            if pause_s > 0 and idx < total:
                time.sleep(pause_s)
    return jsonl_path


def _iter_jsonl(path: Path):
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


BY_ID_ENDPOINTS = ("geometria", "execucao-fisica", "empenho")


def load_obras(
    con: duckdb.DuckDBPyConnection,
    *,
    client=None,
    state_dir: Path = Path("data/obras_state"),
    base_url: str = BASE_URL,
    page_size: int = PAGE_SIZE,
    pause_s: float = 1.0,
    situacao: str | None = None,
    endpoints: tuple[str, ...] = ENDPOINTS,
    by_obra_ids: bool = False,
    progress: bool = False,
    max_retries: int = 4,
    retry_backoff_s: float = 2.0,
) -> dict[str, int]:
    """Fetch Obrasgov tables (resumable) and atomically replace them in DuckDB.

    When `endpoints` is a subset of `ENDPOINTS`, skipped tables are still created empty with
    their full schema so queries never fail on missing tables. When `by_obra_ids=True`,
    `geometria`, `execucao-fisica`, and `empenho` are fetched only for the `id_projeto_investimento`
    values returned by `projeto-investimento`.
    """
    from pergunte.pagamentos_load import ensure_tables as ensure_pagamentos_tables

    selected = set(endpoints)
    own_client = client is None
    if own_client:
        client = httpx.Client(follow_redirects=True, timeout=60, headers={"User-Agent": USER_AGENT})
    try:
        resp = _get_with_retry(
            client,
            f"{base_url.rstrip('/')}/data-atualizacao",
            max_retries=max_retries,
            retry_backoff_s=retry_backoff_s,
        )
        resp.raise_for_status()
        atualizado_em = _parse_date(resp.json().get("data_ultima_atualizacao"))

        proj_params = {"situacao": situacao} if situacao else None
        files: dict[str, Path] = {}
        for ep in ENDPOINTS:
            if ep not in selected:
                continue
            if by_obra_ids and ep in BY_ID_ENDPOINTS:
                continue
            files[ep] = _fetch_paginated(
                client,
                ep,
                state_dir,
                base_url=base_url,
                page_size=page_size,
                pause_s=pause_s,
                extra_params=proj_params if ep == "projeto-investimento" else None,
                progress=progress,
                max_retries=max_retries,
                retry_backoff_s=retry_backoff_s,
            )

        if by_obra_ids and "projeto-investimento" in files:
            obra_ids = sorted(
                {
                    _str(x.get("id_projeto_investimento"))
                    for x in _iter_jsonl(files["projeto-investimento"])
                    if _str(x.get("id_projeto_investimento"))
                }
            )
            for ep in BY_ID_ENDPOINTS:
                if ep not in selected:
                    continue
                files[ep] = _fetch_by_obra_ids(
                    client,
                    ep,
                    obra_ids,
                    state_dir,
                    base_url=base_url,
                    page_size=page_size,
                    pause_s=pause_s,
                    progress=progress,
                    max_retries=max_retries,
                    retry_backoff_s=retry_backoff_s,
                )
    finally:
        if own_client:
            client.close()

    obras_rows = [_flatten_obra(x) for x in _iter_jsonl(files["projeto-investimento"])] if "projeto-investimento" in files else []
    mun_rows = [_flatten_municipio(x) for x in _iter_jsonl(files["geometria"])] if "geometria" in files else []
    par_rows = (
        [_flatten_paralisacao(x) for x in _iter_jsonl(files["historico-situacao-cancelada-paralisada"])]
        if "historico-situacao-cancelada-paralisada" in files
        else []
    )
    exec_raw = [_flatten_execucao(x) for x in _iter_jsonl(files["execucao-fisica"])] if "execucao-fisica" in files else []
    emp_rows = [_flatten_empenho(x) for x in _iter_jsonl(files["empenho"])] if "empenho" in files else []

    # Keep only the latest dt_atualizacao per id_obra in execucao_fisica
    latest_exec: dict[str, tuple] = {}
    for row in exec_raw:
        id_obra, _, dt = row
        prev = latest_exec.get(id_obra)
        if prev is None or (dt is not None and (prev[2] is None or dt >= prev[2])):
            latest_exec[id_obra] = row
    exec_rows = list(latest_exec.values())

    con.execute("BEGIN")
    try:
        con.execute("DROP TABLE IF EXISTS obras")
        con.execute("DROP TABLE IF EXISTS obras_municipios")
        con.execute("DROP TABLE IF EXISTS paralisacoes")
        con.execute("DROP TABLE IF EXISTS execucao_fisica")
        con.execute("DROP TABLE IF EXISTS empenhos_obra")
        con.execute("DROP TABLE IF EXISTS obras_carga")

        con.execute(
            """
            CREATE TABLE obras (
                id VARCHAR,
                nome VARCHAR,
                situacao VARCHAR,
                uf VARCHAR,
                orgao VARCHAR,
                natureza VARCHAR,
                especie VARCHAR,
                eixo VARCHAR,
                tipo VARCHAR,
                subtipo VARCHAR,
                dt_inicio_prevista DATE,
                dt_fim_prevista DATE,
                dt_inicio_efetiva DATE,
                dt_fim_efetiva DATE,
                valor_previsto DECIMAL(18,2),
                populacao_beneficiada BIGINT,
                latitude DOUBLE,
                longitude DOUBLE,
                sistema_origem VARCHAR
            )
            """
        )
        con.execute(
            "CREATE TABLE obras_municipios (id_obra VARCHAR, uf VARCHAR, municipio VARCHAR, cod_ibge VARCHAR)"
        )
        con.execute(
            """
            CREATE TABLE paralisacoes (
                id_obra VARCHAR,
                data DATE,
                situacao VARCHAR,
                justificativa VARCHAR,
                tratativas VARCHAR,
                fase_tratativas VARCHAR
            )
            """
        )
        con.execute(
            "CREATE TABLE execucao_fisica (id_obra VARCHAR, percentual DOUBLE, dt_atualizacao DATE)"
        )
        con.execute(
            """
            CREATE TABLE empenhos_obra (
                id_obra VARCHAR,
                ug VARCHAR,
                numero VARCHAR,
                natureza VARCHAR,
                valor_empenhado DECIMAL(18,2),
                cod_autor_emenda VARCHAR,
                data_emissao DATE
            )
            """
        )
        con.execute("CREATE TABLE obras_carga (atualizado_em DATE, baixado_em TIMESTAMP)")

        if obras_rows:
            con.executemany(
                "INSERT INTO obras VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                obras_rows,
            )
        if mun_rows:
            con.executemany("INSERT INTO obras_municipios VALUES (?, ?, ?, ?)", mun_rows)
        if par_rows:
            con.executemany("INSERT INTO paralisacoes VALUES (?, ?, ?, ?, ?, ?)", par_rows)
        if exec_rows:
            con.executemany("INSERT INTO execucao_fisica VALUES (?, ?, ?)", exec_rows)
        if emp_rows:
            con.executemany("INSERT INTO empenhos_obra VALUES (?, ?, ?, ?, ?, ?, ?)", emp_rows)
        con.execute("INSERT INTO obras_carga VALUES (?, ?)", [atualizado_em, datetime.now()])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise

    ensure_pagamentos_tables(con)

    return {
        "obras": len(obras_rows),
        "obras_municipios": len(mun_rows),
        "paralisacoes": len(par_rows),
        "execucao_fisica": len(exec_rows),
        "empenhos_obra": len(emp_rows),
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Load Obrasgov federal public works into DuckDB")
    p.add_argument("--db", type=Path, default=Path("data/orcamento.duckdb"))
    p.add_argument("--state", type=Path, default=Path("data/obras_state"))
    p.add_argument("--pause", type=float, default=1.0, help="seconds between API requests")
    p.add_argument("--recarregar", action="store_true", help="discard saved pagination checkpoints")
    p.add_argument(
        "--apenas-paralisadas",
        action="store_true",
        help="load only currently stalled works (situacao=Paralisada) plus their municipalities, execution, empenhos, and full paralysis history",
    )
    args = p.parse_args()

    if args.recarregar and args.state.exists():
        for f in args.state.glob("*"):
            f.unlink()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(args.db))
    try:
        kwargs = {"state_dir": args.state, "pause_s": args.pause, "progress": True}
        if args.apenas_paralisadas:
            kwargs["situacao"] = "Paralisada"
            kwargs["by_obra_ids"] = True
        counts = load_obras(con, **kwargs)
        for table, n in counts.items():
            print(f"{table}: {n:,} rows")
    finally:
        con.close()


if __name__ == "__main__":
    main()
