from decimal import Decimal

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


def test_round_trip_with_onca_tables(db_path, tmp_path):
    import json
    from datetime import date
    from pathlib import Path
    from pergunte.bootstrap import ONCA_TABLES, build_from_dir
    from pergunte.obras_load import load_obras
    from pergunte.pagamentos_load import load_pagamentos_period

    fixtures = Path(__file__).parent / "fixtures" / "obrasgov"

    class _Resp:
        def __init__(self, p):
            self._p = p

        def raise_for_status(self):
            pass

        def json(self):
            return self._p

    pages = {
        "data-atualizacao": json.loads((fixtures / "data_atualizacao.json").read_text(encoding="utf-8")),
        "projeto-investimento": json.loads((fixtures / "projetos.json").read_text(encoding="utf-8")),
        "geometria": json.loads((fixtures / "geometria.json").read_text(encoding="utf-8")),
        "historico-situacao-cancelada-paralisada": json.loads((fixtures / "paralisacoes.json").read_text(encoding="utf-8")),
        "execucao-fisica": json.loads((fixtures / "execucao_fisica.json").read_text(encoding="utf-8")),
        "empenho": json.loads((fixtures / "empenho.json").read_text(encoding="utf-8")),
    }

    class _ObrasClient:
        def get(self, url, params=None):
            return _Resp(pages[url.rstrip("/").split("/")[-1]])

    zbytes = (Path(__file__).parent / "fixtures" / "cgu" / "20241203_Despesas.zip").read_bytes()

    class _CguResp:
        status_code = 200
        content = zbytes

        def raise_for_status(self):
            pass

    class _CguClient:
        def get(self, url):
            return _CguResp()

    con = duckdb.connect(str(db_path))
    load_obras(con, client=_ObrasClient(), state_dir=tmp_path / "state", pause_s=0)
    load_pagamentos_period(con, desde=date(2024, 12, 3), ate=date(2024, 12, 3), client=_CguClient(), pause_s=0)
    # motivos_obra is derived from paralisacoes by pergunte.motivos (an offline LLM pass), not by the loader
    con.execute(
        "CREATE TABLE motivos_obra AS SELECT id AS id_obra, NULL::DATE AS data_paralisacao, NULL::VARCHAR AS justificativa, "
        "false AS motivo_informado, 'nao_informado' AS categoria FROM obras"
    )
    # empenhos_portal is written by pergunte.pagamentos_api, next to pagamentos_obra
    con.execute("CREATE TABLE IF NOT EXISTS empenhos_portal (ug VARCHAR, numero VARCHAR, encontrado BOOLEAN, consultado_em TIMESTAMP)")
    con.close()

    out_dir = tmp_path / "release"
    paths = export_parquet(db_path, out_dir)
    assert len(paths) >= 2 + len(ONCA_TABLES)

    rebuilt = tmp_path / "full_rebuilt.duckdb"
    assert build_from_dir(rebuilt, out_dir) is True

    a = duckdb.connect(str(db_path), read_only=True)
    b = duckdb.connect(str(rebuilt), read_only=True)
    for tbl in ("despesas", "carga", *ONCA_TABLES):
        assert a.execute(f"SELECT count(*) FROM {tbl}").fetchone() == b.execute(f"SELECT count(*) FROM {tbl}").fetchone(), tbl
    a.close()
    b.close()


def test_build_from_release_falls_back_to_extra_dir_without_deleting_it(db_path, tmp_path):
    import json
    import shutil
    from pathlib import Path
    from pergunte.bootstrap import ONCA_TABLES, build_from_release
    from pergunte.obras_load import load_obras

    fixtures = Path(__file__).parent / "fixtures" / "obrasgov"

    class _Resp:
        def __init__(self, p):
            self._p = p

        def raise_for_status(self):
            pass

        def json(self):
            return self._p

    pages = {
        "data-atualizacao": json.loads((fixtures / "data_atualizacao.json").read_text(encoding="utf-8")),
        "projeto-investimento": json.loads((fixtures / "projetos.json").read_text(encoding="utf-8")),
        "historico-situacao-cancelada-paralisada": json.loads((fixtures / "paralisacoes.json").read_text(encoding="utf-8")),
    }

    class _Client:
        def get(self, url, params=None):
            return _Resp(pages[url.rstrip("/").split("/")[-1]])

    con = duckdb.connect(str(db_path))
    load_obras(
        con,
        client=_Client(),
        state_dir=tmp_path / "state",
        pause_s=0,
        situacao="Paralisada",
        endpoints=("projeto-investimento", "historico-situacao-cancelada-paralisada"),
    )
    # motivos_obra is derived from paralisacoes by pergunte.motivos (an offline LLM pass), not by the loader
    con.execute(
        "CREATE TABLE motivos_obra AS SELECT id AS id_obra, NULL::DATE AS data_paralisacao, NULL::VARCHAR AS justificativa, "
        "false AS motivo_informado, 'nao_informado' AS categoria FROM obras"
    )
    # empenhos_portal is written by pergunte.pagamentos_api, next to pagamentos_obra
    con.execute("CREATE TABLE IF NOT EXISTS empenhos_portal (ug VARCHAR, numero VARCHAR, encontrado BOOLEAN, consultado_em TIMESTAMP)")
    con.close()

    all_parquets = tmp_path / "all_pq"
    export_parquet(db_path, all_parquets)

    # Simulate remote release having only despesas + carga; local extra_dir having ONCA_TABLES
    remote_dir = tmp_path / "remote"
    remote_dir.mkdir()
    shutil.copy(all_parquets / "despesas.parquet", remote_dir / "despesas.parquet")
    shutil.copy(all_parquets / "carga.parquet", remote_dir / "carga.parquet")

    extra_dir = tmp_path / "seed"
    extra_dir.mkdir()
    for tbl in ONCA_TABLES:
        shutil.copy(all_parquets / f"{tbl}.parquet", extra_dir / f"{tbl}.parquet")

    def fake_download(url: str, dest: Path, *, optional: bool = False) -> Path | None:
        src = remote_dir / url.rsplit("/", 1)[-1]
        if not src.exists():
            if optional:
                return None
            raise FileNotFoundError(src)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, dest)
        return dest

    rebuilt = tmp_path / "out" / "orcamento.duckdb"
    assert build_from_release(rebuilt, "https://example.invalid/release", extra_dir=extra_dir, download_fn=fake_download) is True

    con = duckdb.connect(str(rebuilt), read_only=True)
    assert con.execute("SELECT count(*) FROM despesas").fetchone()[0] == 6
    assert con.execute("SELECT count(*) FROM obras").fetchone()[0] == 3
    assert con.execute("SELECT count(*) FROM paralisacoes").fetchone()[0] == 3
    assert con.execute("SELECT count(*) FROM pagamentos_obra").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM pagamentos_por_obra").fetchone()[0] == 0
    con.close()

    # Seed files in extra_dir must remain untouched
    for tbl in ONCA_TABLES:
        assert (extra_dir / f"{tbl}.parquet").exists()




def test_pagamentos_por_obra_sums_each_payment_once():
    from pergunte.bootstrap import PAGAMENTOS_POR_OBRA_SQL

    con = duckdb.connect()
    con.execute("CREATE TABLE empenhos_obra (id_obra VARCHAR, ug VARCHAR, numero VARCHAR)")
    con.execute("INSERT INTO empenhos_obra VALUES ('A','1','E1'), ('A','1','E2'), ('B','1','E3')")
    con.execute(
        "CREATE TABLE pagamentos_obra (ug VARCHAR, numero VARCHAR, data_pagamento DATE, codigo_pagamento VARCHAR, "
        "valor_pago DECIMAL(18,2), rp_pagos DECIMAL(18,2))"
    )
    con.execute(
        "INSERT INTO pagamentos_obra VALUES ('1','E1','2023-01-01','P1',10,5), ('1','E1','2024-01-01','P2',0,20), "
        "('1','E2','2025-01-01','P3',1,0)"
    )
    con.execute(PAGAMENTOS_POR_OBRA_SQL)
    assert con.execute("SELECT id_obra, total_pago, n_pagamentos FROM pagamentos_por_obra").fetchall() == [
        ("A", Decimal("36.00"), 3)
    ]  # B has an empenho but no payment, so no row
