import json
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

from fakes import FakeLLM
from pergunte.api import create_app
from pergunte.load import load_csv
from pergunte.obras_load import load_obras

MINI_CSV = Path(__file__).parent / "fixtures" / "mini.csv"
OBRAS_FIXTURES = Path(__file__).parent / "fixtures" / "obrasgov"
TUCA_SQL = "SELECT sum(valor_pago) AS total FROM despesas"
ONCA_SQL = "SELECT count(*) AS total FROM obras WHERE situacao = 'Paralisada'"


@pytest.fixture
def full_db(tmp_path) -> Path:
    class _Resp:
        def __init__(self, p):
            self._p = p

        def raise_for_status(self):
            pass

        def json(self):
            return self._p

    pages = {
        "data-atualizacao": json.loads((OBRAS_FIXTURES / "data_atualizacao.json").read_text(encoding="utf-8")),
        "projeto-investimento": json.loads((OBRAS_FIXTURES / "projetos.json").read_text(encoding="utf-8")),
        "geometria": json.loads((OBRAS_FIXTURES / "geometria.json").read_text(encoding="utf-8")),
        "historico-situacao-cancelada-paralisada": json.loads((OBRAS_FIXTURES / "paralisacoes.json").read_text(encoding="utf-8")),
        "execucao-fisica": json.loads((OBRAS_FIXTURES / "execucao_fisica.json").read_text(encoding="utf-8")),
        "empenho": json.loads((OBRAS_FIXTURES / "empenho.json").read_text(encoding="utf-8")),
    }

    class _Client:
        def get(self, url, params=None):
            return _Resp(pages[url.rstrip("/").split("/")[-1]])

    db = tmp_path / "full.duckdb"
    con = duckdb.connect(str(db))
    load_csv(con, MINI_CSV)
    load_obras(con, client=_Client(), state_dir=tmp_path / "state", pause_s=0)
    con.close()
    return db


def _client(full_db, tmp_path, llm):
    app = create_app(
        llm=llm,
        db_path=full_db,
        guard_path=tmp_path / "guard.sqlite",
        cap_usd=0.90,
        per_ip_per_day=20,
        estimate_usd=0.005,
    )
    return TestClient(app), app


def test_explicit_agent_skips_router(full_db, tmp_path):
    llm = FakeLLM(sqls=[ONCA_SQL], route_to="tuca")
    client, _ = _client(full_db, tmp_path, llm)
    r = client.post("/api/ask", json={"question": "Quantas obras paradas?", "agente": "onca"})
    assert r.status_code == 200
    body = r.json()
    assert body["agente"] == "onca"
    assert body["status"] == "ok"
    assert body["rows"] == [[3]]
    assert llm.route_calls == []


def test_auto_route_dispatches_to_onca(full_db, tmp_path):
    llm = FakeLLM(sqls=[ONCA_SQL], route_to="onca")
    client, _ = _client(full_db, tmp_path, llm)
    r = client.post("/api/ask", json={"question": "Quantas obras paradas?"})
    assert r.status_code == 200
    body = r.json()
    assert body["agente"] == "onca"
    assert body["status"] == "ok"
    assert len(llm.route_calls) == 1


def test_auto_route_fora_returns_out_of_scope_without_sql(full_db, tmp_path):
    llm = FakeLLM(sqls=[TUCA_SQL], route_to="fora")
    client, _ = _client(full_db, tmp_path, llm)
    r = client.post("/api/ask", json={"question": "Qual o salário do presidente?"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "out_of_scope"
    assert body["sql"] is None
    assert body["attempts"] == 0
    assert body["agente"] == "fora"
    assert llm.generate_calls == []


def test_cache_keys_by_agent(full_db, tmp_path):
    llm = FakeLLM(sqls=[TUCA_SQL, ONCA_SQL], route_to="tuca")
    client, _ = _client(full_db, tmp_path, llm)
    r1 = client.post("/api/ask", json={"question": "Qual o total?", "agente": "tuca"})
    r2 = client.post("/api/ask", json={"question": "Qual o total?", "agente": "onca"})
    r3 = client.post("/api/ask", json={"question": "Qual o total?", "agente": "onca"})
    assert r1.json()["agente"] == "tuca" and r1.json()["cached"] is False
    assert r2.json()["agente"] == "onca" and r2.json()["cached"] is False
    assert r3.json()["agente"] == "onca" and r3.json()["cached"] is True
    assert r1.json()["rows"] != r2.json()["rows"]


def test_meta_includes_agentes_and_preserves_legacy_fields(full_db, tmp_path):
    llm = FakeLLM(sqls=[TUCA_SQL])
    client, _ = _client(full_db, tmp_path, llm)
    body = client.get("/api/meta").json()
    assert body["registros"] == 6
    assert "agentes" in body
    assert set(body["agentes"]) == {"tuca", "onca"}
    assert body["agentes"]["tuca"]["nome"] == "Tuca"
    assert body["agentes"]["tuca"]["registros"] == 6
    assert body["agentes"]["onca"]["nome"] == "Onça"
    assert body["agentes"]["onca"]["registros"] == 3
    assert len(body["agentes"]["onca"]["exemplos"]) >= 4


def test_meta_filters_onca_examples_when_companion_tables_empty(full_db, tmp_path):
    con = duckdb.connect(str(full_db))
    con.execute("DELETE FROM execucao_fisica")
    con.close()
    llm = FakeLLM(sqls=[TUCA_SQL])
    client, _ = _client(full_db, tmp_path, llm)
    exemplos = client.get("/api/meta").json()["agentes"]["onca"]["exemplos"]
    assert len(exemplos) >= 4
    perguntas = [e["pergunta"].lower() for e in exemplos]
    assert not any("pago" in p for p in perguntas)
    assert not any("execução física" in p for p in perguntas)


def test_ask_with_english_language_passes_context_and_separates_cache(full_db, tmp_path):
    llm = FakeLLM(sqls=[TUCA_SQL, TUCA_SQL], answer_text="The federal government spent R$ 100.")
    client, _ = _client(full_db, tmp_path, llm)

    r_en = client.post("/api/ask", json={"question": "How much was paid?", "agente": "tuca", "idioma": "en"})
    assert r_en.status_code == 200 and r_en.json()["cached"] is False
    assert "english" in llm.answer_contexts[0].lower()

    # Same question in Portuguese must NOT hit the English cache entry
    r_pt = client.post("/api/ask", json={"question": "How much was paid?", "agente": "tuca", "idioma": "pt"})
    assert r_pt.status_code == 200 and r_pt.json()["cached"] is False

    # Repeat in English hits cache
    r_en2 = client.post("/api/ask", json={"question": "How much was paid?", "agente": "tuca", "idioma": "en"})
    assert r_en2.status_code == 200 and r_en2.json()["cached"] is True


def test_ask_english_fora_and_unavailable_payments_return_english(full_db, tmp_path):
    llm_fora = FakeLLM(sqls=[TUCA_SQL], route_to="fora")
    client, _ = _client(full_db, tmp_path, llm_fora)
    r = client.post("/api/ask", json={"question": "What is the president's salary?", "idioma": "en"}).json()
    assert r["status"] == "out_of_scope"
    assert "not in" in r["text"].lower() or "not available" in r["text"].lower()

    pag_sql = (
        "SELECT coalesce(sum(p.valor_pago), 0) AS total_pago FROM obras o "
        "LEFT JOIN empenhos_obra e ON o.id = e.id_obra "
        "LEFT JOIN pagamentos_obra p ON e.ug = p.ug AND e.numero = p.numero"
    )
    llm_pay = FakeLLM(sqls=[pag_sql])
    client2, _ = _client(full_db, tmp_path / "sub", llm_pay)
    r2 = client2.post("/api/ask", json={"question": "How much was paid on stalled works?", "agente": "onca", "idioma": "en"}).json()
    assert r2["answers_question"] is False
    assert r2["rows"] == []
    assert "not yet available in this version" in r2["text"].lower()


def test_meta_includes_english_examples(full_db, tmp_path):
    llm = FakeLLM(sqls=[TUCA_SQL])
    client, _ = _client(full_db, tmp_path, llm)
    agentes = client.get("/api/meta").json()["agentes"]
    assert len(agentes["tuca"]["exemplos_en"]) >= 4
    assert len(agentes["onca"]["exemplos_en"]) >= 4
    assert not any("paid" in ex["pergunta"].lower() for ex in agentes["onca"]["exemplos_en"])


