import duckdb

from fakes import FakeLLM
from pergunte.agents import AGENTS, Agent
from pergunte.graph import ask, build_graph


def test_tuca_registered_in_agents():
    tuca = AGENTS["tuca"]
    assert isinstance(tuca, Agent)
    assert tuca.key == "tuca"
    assert tuca.nome == "Tuca"
    assert tuca.schema_file == "schema.md"
    assert tuca.tables == frozenset({"despesas"})
    assert tuca.classify_prompt
    assert tuca.period_sql
    assert len(tuca.exemplos) >= 1


def test_build_graph_uses_agent_config_and_passes_classify_prompt(tmp_path):
    path = tmp_path / "custom.duckdb"
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE itens (id VARCHAR, valor DOUBLE)")
    con.execute("INSERT INTO itens VALUES ('a', 42.0)")
    con.execute("CREATE TABLE itens_meta (atualizado VARCHAR)")
    con.execute("INSERT INTO itens_meta VALUES ('2026-12')")
    con.close()

    custom = Agent(
        key="custom",
        nome="Custom",
        schema_file="schema.md",
        tables=frozenset({"itens"}),
        classify_prompt="PROMPT_CUSTOM_CLASSIFY",
        period_sql="SELECT atualizado, atualizado FROM itens_meta",
        exemplos=[],
    )
    llm = FakeLLM(sqls=["SELECT sum(valor) AS total FROM itens"])
    r = ask(build_graph(llm, path, agent=custom), "Qual o total?")
    assert r.status == "ok"
    assert r.rows == [[42.0]]
    assert llm.classify_prompts == ["PROMPT_CUSTOM_CLASSIFY"]
    assert "2026-12" in llm.schemas[0]


def test_build_graph_enforces_agent_tables(tmp_path):
    path = tmp_path / "custom2.duckdb"
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE itens (id VARCHAR)")
    con.execute("CREATE TABLE despesas (id VARCHAR)")
    con.execute("INSERT INTO itens VALUES ('a')")
    con.execute("INSERT INTO despesas VALUES ('b')")
    con.execute("CREATE TABLE itens_meta (atualizado VARCHAR)")
    con.execute("INSERT INTO itens_meta VALUES ('2026-12')")
    con.close()

    custom = Agent(
        key="custom",
        nome="Custom",
        schema_file="schema.md",
        tables=frozenset({"itens"}),
        classify_prompt="PROMPT_CUSTOM",
        period_sql="SELECT atualizado, atualizado FROM itens_meta",
        exemplos=[],
    )
    llm = FakeLLM(sqls=["SELECT * FROM despesas", "SELECT count(*) AS n FROM itens"])
    r = ask(build_graph(llm, path, agent=custom), "Quantos itens?")
    assert r.status == "ok" and r.attempts == 2
    assert "table not allowed" in llm.generate_calls[1][0][1]
