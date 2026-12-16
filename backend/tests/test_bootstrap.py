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

