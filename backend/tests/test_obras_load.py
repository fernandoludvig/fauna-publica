import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

from pergunte.obras_load import load_obras

FIXTURES = Path(__file__).parent / "fixtures" / "obrasgov"


class FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


class FakeHttpClient:
    def __init__(self, pages: dict[str, list[dict]], fail_once: tuple[str, int] | None = None):
        self.pages = pages
        self.fail_once = fail_once
        self.failed = False
        self.calls: list[tuple[str, int | None]] = []

    def get(self, url: str, params: dict | None = None):
        endpoint = url.rstrip("/").split("/")[-1]
        page = (params or {}).get("pagina")
        self.calls.append((endpoint, page))
        if self.fail_once == (endpoint, page) and not self.failed:
            self.failed = True
            raise RuntimeError("transient network drop")
        if endpoint == "data-atualizacao":
            return FakeResponse(self.pages[endpoint][0])
        idx = (page or 1) - 1
        return FakeResponse(self.pages[endpoint][idx])


def _fixture_pages() -> dict[str, list[dict]]:
    return {
        "data-atualizacao": [json.loads((FIXTURES / "data_atualizacao.json").read_text(encoding="utf-8"))],
        "projeto-investimento": [json.loads((FIXTURES / "projetos.json").read_text(encoding="utf-8"))],
        "geometria": [json.loads((FIXTURES / "geometria.json").read_text(encoding="utf-8"))],
        "historico-situacao-cancelada-paralisada": [json.loads((FIXTURES / "paralisacoes.json").read_text(encoding="utf-8"))],
        "execucao-fisica": [json.loads((FIXTURES / "execucao_fisica.json").read_text(encoding="utf-8"))],
        "empenho": [json.loads((FIXTURES / "empenho.json").read_text(encoding="utf-8"))],
    }


def test_load_obras_flattens_and_casts_types(tmp_path):
    db = tmp_path / "obras.duckdb"
    con = duckdb.connect(str(db))
    load_obras(con, client=FakeHttpClient(_fixture_pages()), state_dir=tmp_path / "state", pause_s=0)

    assert con.execute("SELECT count(*) FROM obras").fetchone()[0] == 3
    row = con.execute(
        "SELECT nome, situacao, uf, orgao, eixo, tipo, subtipo, dt_inicio_prevista, dt_inicio_efetiva, "
        "valor_previsto, populacao_beneficiada, latitude, longitude, sistema_origem "
        "FROM obras WHERE id = '50252.12-50'"
    ).fetchone()
    assert row[0] == "Construção de Ginásio"
    assert row[1] == "Paralisada"
    assert row[2] == "AC"
    assert row[3] == "MINISTERIO DA ECONOMIA"
    assert (row[4], row[5], row[6]) == ("Social", "Esporte", "Centro Olímpico e Para-Olímpico")
    assert row[7] == date(2024, 12, 20)
    assert row[8] == date(2025, 1, 10)
    assert row[9] == Decimal("3486496.86")  # sum of both investimentos_previstos
    assert row[10] == 25000
    assert row[11] == pytest.approx(-10.15359)
    assert row[12] == pytest.approx(-67.73871)
    assert row[13] == "Transferegov.br"

    # municipios: one obra can have multiple rows
    assert con.execute("SELECT count(*) FROM obras_municipios WHERE id_obra = '85472.26-00'").fetchone()[0] == 2

    # paralisacoes
    assert con.execute("SELECT count(*) FROM paralisacoes").fetchone()[0] == 3
    p_row = con.execute("SELECT data, situacao, justificativa FROM paralisacoes WHERE id_obra = '50252.12-50'").fetchone()
    assert p_row[0] == date(2026, 12, 1)
    assert p_row[1] == "Paralisada"
    assert "prazo" in p_row[2].lower()

    # execucao_fisica keeps ONLY the most recent dt_atualizacao per id_obra
    assert con.execute("SELECT count(*) FROM execucao_fisica WHERE id_obra = '50252.12-50'").fetchone()[0] == 1
    ef = con.execute("SELECT percentual, dt_atualizacao FROM execucao_fisica WHERE id_obra = '50252.12-50'").fetchone()
    assert ef == (45.5, date(2026, 12, 14))

    # empenhos_obra normalizes ug to 6-char string and parses date
    e_row = con.execute(
        "SELECT ug, numero, natureza, valor_empenhado, data_emissao FROM empenhos_obra WHERE id_obra = '50252.12-50'"
    ).fetchone()
    assert e_row == ("110594", "2022NE000490", "444251", Decimal("500000.00"), date(2024, 12, 3))

    # obras_carga records API update date and download timestamp
    carga = con.execute("SELECT atualizado_em, baixado_em FROM obras_carga").fetchone()
    assert carga[0] == date(2026, 12, 16)
    assert carga[1] is not None
    con.close()


def test_load_obras_is_idempotent(tmp_path):
    db = tmp_path / "obras.duckdb"
    con = duckdb.connect(str(db))
    load_obras(con, client=FakeHttpClient(_fixture_pages()), state_dir=tmp_path / "s1", pause_s=0)
    load_obras(con, client=FakeHttpClient(_fixture_pages()), state_dir=tmp_path / "s2", pause_s=0)
    assert con.execute("SELECT count(*) FROM obras").fetchone()[0] == 3
    assert con.execute("SELECT count(*) FROM obras_municipios").fetchone()[0] == 3
    assert con.execute("SELECT count(*) FROM paralisacoes").fetchone()[0] == 3
    assert con.execute("SELECT count(*) FROM empenhos_obra").fetchone()[0] == 3
    assert con.execute("SELECT count(*) FROM obras_carga").fetchone()[0] == 1
    con.close()


def test_load_obras_resumes_after_interruption(tmp_path):
    pages = _fixture_pages()
    all_proj = pages["projeto-investimento"][0]["data"]
    pages["projeto-investimento"] = [
        {"data": all_proj[:2], "total_pages": 2, "total_items": 3, "page_number": 1, "page_size": 2},
        {"data": all_proj[2:], "total_pages": 2, "total_items": 3, "page_number": 2, "page_size": 2},
    ]
    state_dir = tmp_path / "resume_state"
    db = tmp_path / "obras.duckdb"
    con = duckdb.connect(str(db))

    client1 = FakeHttpClient(pages, fail_once=("projeto-investimento", 2))
    with pytest.raises(RuntimeError, match="transient network drop"):
        load_obras(con, client=client1, state_dir=state_dir, pause_s=0)

    # Second run resumes from page 2 without re-fetching page 1
    client2 = FakeHttpClient(pages)
    load_obras(con, client=client2, state_dir=state_dir, pause_s=0)
    proj_pages_fetched_in_run2 = [p for ep, p in client2.calls if ep == "projeto-investimento"]
    assert proj_pages_fetched_in_run2 == [2]
    assert con.execute("SELECT count(*) FROM obras").fetchone()[0] == 3
    con.close()


def test_load_obras_partial_endpoints_creates_empty_companion_tables(tmp_path):
    pages = _fixture_pages()
    seen_params: list[tuple[str, dict | None]] = []

    class TrackingClient(FakeHttpClient):
        def get(self, url: str, params: dict | None = None):
            seen_params.append((url.rstrip("/").split("/")[-1], params))
            return super().get(url, params=params)

    client = TrackingClient(pages)
    db = tmp_path / "partial.duckdb"
    con = duckdb.connect(str(db))
    counts = load_obras(
        con,
        client=client,
        state_dir=tmp_path / "state",
        pause_s=0,
        situacao="Paralisada",
        endpoints=("projeto-investimento", "historico-situacao-cancelada-paralisada"),
    )

    called_endpoints = {ep for ep, _ in seen_params}
    assert called_endpoints == {"data-atualizacao", "projeto-investimento", "historico-situacao-cancelada-paralisada"}
    proj_params = [p for ep, p in seen_params if ep == "projeto-investimento"][0]
    assert proj_params["situacao"] == "Paralisada"

    assert counts["obras"] == 3
    assert counts["paralisacoes"] == 3
    assert counts["obras_municipios"] == 0
    assert counts["execucao_fisica"] == 0
    assert counts["empenhos_obra"] == 0

    for empty_table in ("obras_municipios", "execucao_fisica", "empenhos_obra", "pagamentos_obra"):
        assert con.execute(f"SELECT count(*) FROM {empty_table}").fetchone()[0] == 0
    con.close()


def test_load_obras_retries_transient_5xx(tmp_path):
    pages = _fixture_pages()
    attempts = {"count": 0}

    class Flaky503Client(FakeHttpClient):
        def get(self, url: str, params: dict | None = None):
            endpoint = url.rstrip("/").split("/")[-1]
            if endpoint == "empenho" and attempts["count"] == 0:
                attempts["count"] += 1
                return FakeResponse({}, status_code=503)
            return super().get(url, params=params)

    con = duckdb.connect(str(tmp_path / "retry.duckdb"))
    counts = load_obras(
        con,
        client=Flaky503Client(pages),
        state_dir=tmp_path / "state",
        pause_s=0,
        endpoints=("empenho",),
        max_retries=2,
        retry_backoff_s=0,
    )
    assert attempts["count"] == 1
    assert counts["empenhos_obra"] == 3
    con.close()


def test_load_obras_by_obra_ids_filters_and_resumes(tmp_path):
    pages = _fixture_pages()
    calls: list[tuple[str, str | None]] = []
    failed_once = {"done": False}

    class ByIdClient:
        def get(self, url: str, params: dict | None = None):
            ep = url.rstrip("/").split("/")[-1]
            oid = (params or {}).get("id_projeto_investimento")
            calls.append((ep, oid))
            if ep == "empenho" and oid == "85472.26-00" and not failed_once["done"]:
                failed_once["done"] = True
                raise RuntimeError("interrupted mid-batch")
            if ep == "data-atualizacao":
                return FakeResponse(pages[ep][0])
            raw_items = pages[ep][0]["data"]
            if oid is not None:
                raw_items = [x for x in raw_items if str(x.get("id_projeto_investimento")) == oid]
            return FakeResponse({"data": raw_items, "total_pages": 1, "total_items": len(raw_items), "page_number": 1, "page_size": 100})

    state_dir = tmp_path / "by_id_state"
    con = duckdb.connect(str(tmp_path / "by_id.duckdb"))

    with pytest.raises(RuntimeError, match="interrupted mid-batch"):
        load_obras(con, client=ByIdClient(), state_dir=state_dir, pause_s=0, situacao="Paralisada", by_obra_ids=True)

    # Second run resumes without re-fetching already completed obra_ids for empenho
    calls.clear()
    counts = load_obras(con, client=ByIdClient(), state_dir=state_dir, pause_s=0, situacao="Paralisada", by_obra_ids=True)
    empenho_ids_run2 = [oid for ep, oid in calls if ep == "empenho"]
    assert "50252.12-50" not in empenho_ids_run2  # already checkpointed before interruption
    assert "85472.26-00" in empenho_ids_run2
    assert counts["obras"] == 3
    assert counts["obras_municipios"] == 3
    assert counts["paralisacoes"] == 3
    assert counts["execucao_fisica"] == 2
    assert counts["empenhos_obra"] == 2  # excludes unrelated obra 39469.52-82
    con.close()



