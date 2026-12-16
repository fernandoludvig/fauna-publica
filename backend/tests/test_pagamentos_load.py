from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

from pergunte.pagamentos_load import Blocked, load_pagamentos_period, parse_empenho_key

FIXTURE_ZIP = Path(__file__).parent / "fixtures" / "cgu" / "20241203_Despesas.zip"


class FakeResp:
    def __init__(self, content: bytes = b"", status_code: int = 200):
        self.content = content
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeCguClient:
    def __init__(self, responses: dict[str, FakeResp]):
        self.responses = responses
        self.requested: list[str] = []

    def get(self, url: str):
        day = url.rsplit("/", 1)[-1].split("_")[0]
        self.requested.append(day)
        return self.responses.get(day, FakeResp(status_code=404))


def _db_with_empenhos(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(tmp_path / "obras.duckdb"))
    con.execute(
        """
        CREATE TABLE empenhos_obra (
            id_obra VARCHAR, ug VARCHAR, numero VARCHAR, natureza VARCHAR,
            valor_empenhado DECIMAL(18,2), cod_autor_emenda VARCHAR, data_emissao DATE
        )
        """
    )
    con.execute(
        "INSERT INTO empenhos_obra VALUES ('50252.12-50', '110594', '2022NE000490', '444251', 500000.00, '0', DATE '2024-12-03')"
    )
    return con


def test_parse_empenho_key_slices_ug_and_numero():
    assert parse_empenho_key("167017000012024NE000022") == ("167017", "2024NE000022")
    assert parse_empenho_key("110594000012022NE000490") == ("110594", "2022NE000490")


def test_load_pagamentos_filters_to_obra_keys_and_casts_values(tmp_path):
    con = _db_with_empenhos(tmp_path)
    client = FakeCguClient({"20241203": FakeResp(FIXTURE_ZIP.read_bytes(), 200)})
    stats = load_pagamentos_period(
        con,
        desde=date(2024, 12, 3),
        ate=date(2024, 12, 3),
        client=client,
        pause_s=0,
    )
    assert stats["pagamentos"] == 2
    assert stats["empenhos_cgu"] == 1

    # Non-matching UG 999999 must be excluded
    rows = con.execute(
        "SELECT ug, numero, data_pagamento, codigo_pagamento, valor_pago, rp_pagos FROM pagamentos_obra ORDER BY codigo_pagamento"
    ).fetchall()
    assert rows == [
        ("110594", "2022NE000490", date(2024, 12, 3), "110594000012024OB000101", Decimal("125000.50"), Decimal("0.00")),
        ("110594", "2022NE000490", date(2024, 12, 3), "110594000012024OB000102", Decimal("0.00"), Decimal("45000.25")),
    ]
    emp = con.execute("SELECT ug, numero, data_emissao, valor_empenho FROM empenhos_cgu").fetchall()
    assert emp == [("110594", "2022NE000490", date(2024, 12, 3), Decimal("500000.00"))]
    con.close()


def test_load_pagamentos_is_idempotent_and_resumes(tmp_path):
    con = _db_with_empenhos(tmp_path)
    zbytes = FIXTURE_ZIP.read_bytes()
    client1 = FakeCguClient({"20241203": FakeResp(zbytes, 200), "20241204": FakeResp(status_code=403)})

    # Stops cleanly on 403 after loading 20241203
    with pytest.raises(Blocked):
        load_pagamentos_period(con, desde=date(2024, 12, 3), ate=date(2024, 12, 4), client=client1, pause_s=0)
    assert con.execute("SELECT count(*) FROM pagamentos_obra").fetchone()[0] == 2

    # Resume skips 20241203 and fetches only 20241204
    client2 = FakeCguClient({"20241203": FakeResp(zbytes, 200), "20241204": FakeResp(zbytes, 200)})
    load_pagamentos_period(con, desde=date(2024, 12, 3), ate=date(2024, 12, 4), client=client2, pause_s=0)
    assert client2.requested == ["20241204"]
    assert con.execute("SELECT count(*) FROM pagamentos_obra").fetchone()[0] == 4

    # Re-loading 20241203 replaces cleanly without duplicating
    client3 = FakeCguClient({"20241203": FakeResp(zbytes, 200)})
    load_pagamentos_period(con, desde=date(2024, 12, 3), ate=date(2024, 12, 3), client=client3, pause_s=0, recarregar=True)
    assert con.execute("SELECT count(*) FROM pagamentos_obra").fetchone()[0] == 4
    con.close()


def test_load_pagamentos_retries_5xx_but_stops_on_403(tmp_path):
    con = _db_with_empenhos(tmp_path)
    zbytes = FIXTURE_ZIP.read_bytes()
    seen = {"20241203": 0, "20241204": 0}

    class FlakyCguClient:
        def get(self, url: str):
            day = url.rsplit("/", 1)[-1].split("_")[0]
            seen[day] = seen.get(day, 0) + 1
            if day == "20241203" and seen[day] == 1:
                return FakeResp(status_code=502)
            if day == "20241203":
                return FakeResp(zbytes, 200)
            return FakeResp(status_code=403)

    with pytest.raises(Blocked):
        load_pagamentos_period(
            con,
            desde=date(2024, 12, 3),
            ate=date(2024, 12, 4),
            client=FlakyCguClient(),
            pause_s=0,
            max_retries=2,
            retry_backoff_s=0,
        )
    assert seen["20241203"] == 2
    assert seen["20241204"] == 1  # never retried 403
    assert con.execute("SELECT count(*) FROM pagamentos_obra").fetchone()[0] == 2
    con.close()

