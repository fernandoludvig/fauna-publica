import json
from pathlib import Path

import duckdb

from fakes import FakeLLM
from pergunte import schema_prompt
from pergunte.agents import AGENTS
from pergunte.graph import ask, build_graph
from pergunte.obras_load import load_obras

OBRAS_FIXTURES = Path(__file__).parent / "fixtures" / "obrasgov"


def _make_obras_db(tmp_path: Path) -> Path:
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

    db = tmp_path / "onca.duckdb"
    con = duckdb.connect(str(db))
    load_obras(con, client=_Client(), state_dir=tmp_path / "state", pause_s=0)
    con.close()
    return db


def test_schema_onca_mentions_traps():
    text = schema_prompt("schema_onca.md")
    for needle in [
        "FNDE",
        "Paralisada",
        "paralisacoes",
        "valor_previsto",
        "valor_empenhado",
        "DISTINCT",
        "strip_accents",
        "obras_municipios",
    ]:
        assert needle in text, needle


def test_schema_onca_lists_key_columns():
    text = schema_prompt("schema_onca.md")
    for col in [
        "situacao",
        "orgao",
        "valor_previsto",
        "municipio",
        "cod_ibge",
        "justificativa",
        "percentual",
        "ug",
        "numero",
        "valor_empenhado",
        "cod_autor_emenda",
    ]:
        assert f"`{col}`" in text, col


def test_onca_registered_and_runs_graph_with_fake_llm(tmp_path):
    db = _make_obras_db(tmp_path)
    onca = AGENTS["onca"]
    assert onca.key == "onca"
    assert {"obras", "obras_municipios", "paralisacoes", "execucao_fisica", "empenhos_obra"} <= onca.tables

    sql = (
        "SELECT o.uf, count(*) AS total_paralisadas "
        "FROM obras o JOIN paralisacoes p ON o.id = p.id_obra "
        "WHERE o.situacao = 'Paralisada' GROUP BY o.uf ORDER BY total_paralisadas DESC"
    )
    llm = FakeLLM(sqls=[sql], answer_text="Foram encontradas 2 obras paralisadas com histórico.")
    r = ask(build_graph(llm, db, agent=onca), "Quantas obras paralisadas por UF?")
    assert r.status == "ok" and r.attempts == 1
    assert r.chart == "bar"
    assert llm.classify_prompts == [onca.classify_prompt]
    assert "2026-12" in llm.schemas[0]


def test_onca_rejects_despesas_table(tmp_path):
    db = _make_obras_db(tmp_path)
    onca = AGENTS["onca"]
    llm = FakeLLM(sqls=["SELECT * FROM despesas", "SELECT count(*) AS n FROM obras WHERE situacao = 'Paralisada'"])
    r = ask(build_graph(llm, db, agent=onca), "Quantas obras paradas?")
    assert r.status == "ok" and r.attempts == 2
    assert "table not allowed" in llm.generate_calls[1][0][1]
    assert r.rows == [[3]]


def test_onca_includes_pagamentos_and_coverage_rules():
    from pergunte import prompts

    onca = AGENTS["onca"]
    assert "pagamentos_obra" in onca.tables
    schema = schema_prompt("schema_onca.md")
    for needle in ["pagamentos_obra", "obras_com_pagamento", "total_obras", "cobertura", "rp_pagos"]:
        assert needle in schema, needle
    assert "cobertura" in prompts.ANSWER_ONCA.lower() or "encontrados para" in prompts.ANSWER_ONCA.lower()


def test_coverage_columns_are_not_hidden_by_chart_or_api(tmp_path):
    from datetime import date
    from fastapi.testclient import TestClient
    from pergunte.api import create_app
    from pergunte.chart import choose_chart
    from pergunte.load import load_csv
    from pergunte.pagamentos_load import load_pagamentos_period

    db = _make_obras_db(tmp_path)
    con = duckdb.connect(str(db))
    load_csv(con, Path(__file__).parent / "fixtures" / "mini.csv")
    zip_bytes = (Path(__file__).parent / "fixtures" / "cgu" / "20241203_Despesas.zip").read_bytes()

    class _Resp:
        status_code = 200
        content = zip_bytes

        def raise_for_status(self):
            pass

    class _Client:
        def get(self, url):
            return _Resp()

    load_pagamentos_period(con, desde=date(2024, 12, 3), ate=date(2024, 12, 3), client=_Client(), pause_s=0)
    con.close()

    sql = (
        "SELECT o.uf, coalesce(sum(p.valor_pago + p.rp_pagos), 0) AS total_pago, "
        "count(DISTINCT CASE WHEN p.codigo_pagamento IS NOT NULL THEN o.id END) AS obras_com_pagamento, "
        "count(DISTINCT o.id) AS total_obras "
        "FROM obras o "
        "LEFT JOIN empenhos_obra e ON o.id = e.id_obra "
        "LEFT JOIN pagamentos_obra p ON e.ug = p.ug AND e.numero = p.numero "
        "WHERE o.situacao = 'Paralisada' "
        "GROUP BY o.uf ORDER BY total_pago DESC"
    )
    llm = FakeLLM(sqls=[sql], answer_text="Foram pagos R$ 170,0 mil (pagamentos encontrados para 1 de 3 obras, jan/2023–nov/2026).")
    app = create_app(llm=llm, db_path=db, guard_path=tmp_path / "guard.sqlite", cap_usd=0.90, estimate_usd=0.005)
    body = TestClient(app).post("/api/ask", json={"question": "Quanto foi pago em obras paradas por UF?", "agente": "onca"}).json()
    assert body["status"] == "ok"
    assert body["agente"] == "onca"
    assert "obras_com_pagamento" in body["columns"]
    assert "total_obras" in body["columns"]
    assert body["chart"] == "table"  # preserves coverage columns instead of collapsing to 2-column bar
    assert choose_chart(body["columns"], [tuple(r) for r in body["rows"]]) == "table"
    # AC has 1 obra with 170000.75 paid (125000.50 + 45000.25)
    ac_row = [r for r in body["rows"] if r[0] == "AC"][0]
    assert ac_row[1] == 170000.75
    assert ac_row[2] == 1 and ac_row[3] == 1


def test_onca_graph_adds_coverage_notes_for_partial_load(tmp_path):
    db = tmp_path / "partial_onca.duckdb"
    con = duckdb.connect(str(db))
    pages = {
        "data-atualizacao": json.loads((OBRAS_FIXTURES / "data_atualizacao.json").read_text(encoding="utf-8")),
        "projeto-investimento": json.loads((OBRAS_FIXTURES / "projetos.json").read_text(encoding="utf-8")),
        "historico-situacao-cancelada-paralisada": json.loads((OBRAS_FIXTURES / "paralisacoes.json").read_text(encoding="utf-8")),
    }

    class _Resp:
        def __init__(self, p):
            self._p = p

        def raise_for_status(self):
            pass

        def json(self):
            return self._p

    class _Client:
        def get(self, url, params=None):
            return _Resp(pages[url.rstrip("/").split("/")[-1]])

    load_obras(
        con,
        client=_Client(),
        state_dir=tmp_path / "state",
        pause_s=0,
        situacao="Paralisada",
        endpoints=("projeto-investimento", "historico-situacao-cancelada-paralisada"),
    )
    con.close()

    llm = FakeLLM(sqls=["SELECT count(*) AS n FROM obras WHERE situacao = 'Paralisada'"])
    r = ask(build_graph(llm, db, agent=AGENTS["onca"]), "Quantas obras estão paradas?")
    assert r.status == "ok"
    for text in (llm.schemas[0], llm.answer_contexts[0]):
        assert "apenas" in text.lower() and "paralisada" in text.lower()
        assert "pagamentos_obra" in text
        assert "execucao_fisica" in text


def test_onca_graph_omits_coverage_notes_when_full_tables_loaded(tmp_path):
    from datetime import date
    from decimal import Decimal

    db = _make_obras_db(tmp_path)
    con = duckdb.connect(str(db))
    con.execute(
        "INSERT INTO obras VALUES ('99999.00-01', 'Obra Concluida', 'Concluída', 'SP', 'MEC', '', '', '', '', '', "
        "NULL, NULL, NULL, NULL, 1000.00, 100, NULL, NULL, 'SISMOB')"
    )
    con.execute(
        "INSERT INTO pagamentos_obra VALUES ('110594', '2022NE000490', ?, 'PAG1', ?, ?)",
        [date(2024, 12, 3), Decimal("100.00"), Decimal("0.00")],
    )
    con.close()

    llm = FakeLLM(sqls=["SELECT count(*) AS n FROM obras"])
    r = ask(build_graph(llm, db, agent=AGENTS["onca"]), "Quantas obras no total?")
    assert r.status == "ok"
    for text in (llm.schemas[0], llm.answer_contexts[0]):
        assert "Recorte atual da base" not in text
        assert "Tabelas ainda sem registros" not in text


def test_onca_empty_pagamentos_returns_unavailable_without_number(tmp_path):
    db = _make_obras_db(tmp_path)  # has obras/empenhos/etc. but 0 rows in pagamentos_obra
    sql = (
        "SELECT coalesce(sum(p.valor_pago + p.rp_pagos), 0) AS total_pago, "
        "count(DISTINCT CASE WHEN p.codigo_pagamento IS NOT NULL THEN o.id END) AS obras_com_pagamento, "
        "count(DISTINCT o.id) AS total_obras "
        "FROM obras o LEFT JOIN empenhos_obra e ON o.id = e.id_obra "
        "LEFT JOIN pagamentos_obra p ON e.ug = p.ug AND e.numero = p.numero"
    )
    # Even if the model tried to return R$ 0 with answers_question=True, graph enforces the v1 no-payment rule
    llm = FakeLLM(sqls=[sql], answer_text="Foram pagos R$ 0 (pagamentos encontrados para 0 de 3 obras).", answers_question=True)
    r = ask(build_graph(llm, db, agent=AGENTS["onca"]), "Quanto já foi pago em obras paralisadas?")
    assert r.status == "ok"
    assert r.answers_question is False
    assert r.rows == [] and r.chart is None
    assert "valor pago ainda não está disponível nesta versão" in r.text.lower()





def test_onca_can_read_motivos_and_the_dictionary_explains_coverage():
    from pergunte.agents import AGENTS
    from pergunte.bootstrap import ONCA_TABLES

    assert "motivos_obra" in AGENTS["onca"].tables
    assert "motivos_obra" in ONCA_TABLES
    text = (Path(__file__).parents[1] / "pergunte" / "schema_onca.md").read_text(encoding="utf-8")
    for needle in ["motivos_obra", "motivo_informado", "nao_informado", "empresa_contratada", "motivo informado para"]:
        assert needle in text, needle


def test_payments_come_from_the_portal_api_with_no_fixed_period():
    from pergunte.agents import AGENTS
    from pergunte.bootstrap import ONCA_TABLES
    from pergunte import prompts

    assert "empenhos_portal" in AGENTS["onca"].tables and "empenhos_portal" in ONCA_TABLES
    text = (Path(__file__).parents[1] / "pergunte" / "schema_onca.md").read_text(encoding="utf-8")
    assert "empenhos_portal" in text and "API do Portal da Transparência" in text
    # the daily-file period no longer applies: the API returns every payment the Portal holds
    assert "jan/2023–nov/2026" not in text and "jan/2023–nov/2026" not in prompts.ANSWER_ONCA
