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
