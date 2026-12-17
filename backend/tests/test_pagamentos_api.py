import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

from pergunte.pagamentos_api import codigo_empenho, load, pagamentos_do_empenho, parse_valor_br

FIX = Path(__file__).parent / "fixtures" / "portal"
KNOWN = "167017000012024NE000022"  # a real works commitment: its 6 payments add up to the commitment, R$ 312,707.96


def fake_get(calls=None):
    def get(rota: str):
        if calls is not None:
            calls.append(rota)
        if rota == f"documentos/{KNOWN}":
            return json.loads((FIX / "documento.json").read_text(encoding="utf-8"))
        if rota.startswith("documentos/"):
            return None  # the API answers 200 with an empty body for a commitment it doesn't know
        if rota.startswith(f"documentos-relacionados?codigoDocumento={KNOWN}"):
            return json.loads((FIX / "relacionados.json").read_text(encoding="utf-8"))
        if rota.startswith("empenhos-impactados?codigoDocumento="):
            pag = rota.split("codigoDocumento=")[1].split("&")[0]
            return json.loads((FIX / f"impactados_{pag}.json").read_text(encoding="utf-8"))
        raise AssertionError(rota)

    return get


def test_codigo_empenho():
    assert codigo_empenho("167017", "2024NE000022") == KNOWN
    assert codigo_empenho("2101", "2024NE000001") == "002101000012024NE000001"


@pytest.mark.parametrize("s,v", [("256.080,15", "256080.15"), ("- 27.269,80", "-27269.80"), ("-1.000,00", "-1000.00"), ("0,00", "0"), ("-", "0"), ("", "0"), (None, "0")])
def test_parse_valor_br(s, v):
    assert parse_valor_br(s) == Decimal(v)


def test_payments_of_a_known_commitment_add_up_to_it():
    rows = pagamentos_do_empenho(fake_get(), KNOWN)
    assert len(rows) == 6
    assert sum(r[2] + r[3] for r in rows) == Decimal("312707.96")
    assert (date(2024, 12, 12), "167017000012024OB000051", Decimal("256080.15"), Decimal("0")) in rows


def test_unknown_commitment_returns_none():
    assert pagamentos_do_empenho(fake_get(), "167017000012024NE999999") is None


def _db_with_commitments():
    con = duckdb.connect()
    con.execute("CREATE TABLE empenhos_obra (id_obra VARCHAR, ug VARCHAR, numero VARCHAR)")
    con.execute("INSERT INTO empenhos_obra VALUES ('A','167017','2024NE000022'), ('A','167017','2024NE000022'), ('B','167017','2024NE999999')")
    return con


def test_load_records_payments_and_which_commitments_were_found():
    con = _db_with_commitments()
    stats = load(con, fake_get(), pause_s=0)
    assert stats == {"consultados": 2, "encontrados": 1, "pagamentos": 6}
    assert con.execute("SELECT count(*), sum(valor_pago + rp_pagos) FROM pagamentos_obra").fetchone() == (6, Decimal("312707.96"))
    assert dict(con.execute("SELECT numero, encontrado FROM empenhos_portal").fetchall()) == {
        "2024NE000022": True,
        "2024NE999999": False,
    }


def test_load_is_resumable():
    con = _db_with_commitments()
    load(con, fake_get(), pause_s=0)
    calls = []
    stats = load(con, fake_get(calls), pause_s=0)
    assert calls == [] and stats["consultados"] == 0
    assert con.execute("SELECT count(*) FROM pagamentos_obra").fetchone()[0] == 6


def test_tries_the_units_own_gestao_when_00001_misses():
    # universities and federal institutes (UG 153xxx/158xxx) use their own gestão, e.g. 15251
    own = "153032152512024NE000010"
    calls = []

    def get(rota):
        calls.append(rota)
        if rota == f"documentos/{own}":
            return {"documento": own}
        if rota.startswith("documentos/"):
            return None
        if rota.startswith(f"documentos-relacionados?codigoDocumento={own}"):
            return []
        raise AssertionError(rota)

    con = duckdb.connect()
    con.execute("CREATE TABLE empenhos_obra (id_obra VARCHAR, ug VARCHAR, numero VARCHAR)")
    con.execute("INSERT INTO empenhos_obra VALUES ('A','153032','2024NE000010')")
    stats = load(con, get, pause_s=0, gestoes={"153032": ["15251"]})
    assert stats["encontrados"] == 1
    assert calls[0] == "documentos/153032000012024NE000010"  # 00001 is still tried first
    assert con.execute("SELECT encontrado, gestao FROM empenhos_portal").fetchone() == (True, "15251")


def test_retry_misses_requeries_only_not_found():
    con = _db_with_commitments()
    load(con, fake_get(), pause_s=0)
    calls = []
    stats = load(con, fake_get(calls), pause_s=0, retry_misses=True)
    assert stats["consultados"] == 1 and calls == ["documentos/167017000012024NE999999"]


class _R:
    def __init__(self, status, body=b"", location=""):
        self.status_code, self.content, self.headers = status, body, {"location": location}

    def json(self):
        return json.loads(self.content)


class _Client:
    def __init__(self, responses):
        self.responses, self.urls = list(responses), []

    def get(self, url):
        self.urls.append(url)
        return self.responses.pop(0)


def test_http_get_waits_out_a_rate_limit_block_and_retries():
    from pergunte.pagamentos_api import http_get

    block = _R(302, location="https://api.portaldatransparencia.gov.br/api-de-dados/bloqueio-acesso?chaveApi=SECRET")
    client = _Client([block, _R(200, b'{"ok": 1}')])
    waits = []
    get = http_get("SECRET", client=client, sleep=waits.append, min_interval_s=0)
    assert get("documentos/X") == {"ok": 1}
    assert len(client.urls) == 2 and waits and max(waits) >= 60


def test_http_get_errors_never_carry_the_key():
    from pergunte.pagamentos_api import http_get

    block = _R(302, location="https://api.portaldatransparencia.gov.br/api-de-dados/bloqueio-acesso?chaveApi=SECRET")
    get = http_get("SECRET", client=_Client([block] * 10), sleep=lambda s: None, min_interval_s=0, max_retries=2)
    with pytest.raises(RuntimeError) as e:
        get("documentos/X")
    assert "SECRET" not in str(e.value) and "SECRET" not in repr(e.value.__cause__ or "")
