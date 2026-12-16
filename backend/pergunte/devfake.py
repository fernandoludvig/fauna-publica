"""A canned model for running the site locally without an API key (FAKE_LLM=1). Never used in production."""

from pergunte.llm import Usage
from pergunte.sqlguard import QueryResult


class DevFakeLLM:
    def route(self, question):
        q = question.lower()
        if "salário" in q or "salario" in q or "capital" in q:
            return "fora", Usage(cost_usd=0.0002)
        if any(w in q for w in ("obra", "paralisad", "parad", "execução física", "execucao fisica")):
            return "onca", Usage(cost_usd=0.0002)
        return "tuca", Usage(cost_usd=0.0002)

    def classify(self, question, prompt=None):
        q = question.lower()
        return ("salário" not in q and "salario" not in q and "capital" not in q), "", Usage(cost_usd=0.0004)

    def generate_sql(self, question, schema, previous, prompt=None):
        q = question.lower()
        if "Tabela `obras`" in schema:
            if "uf" in q or "estado" in q:
                sql = "SELECT uf, count(*) AS total_obras FROM obras WHERE situacao = 'Paralisada' GROUP BY 1 ORDER BY 2 DESC LIMIT 10"
            elif "situação" in q or "situacao" in q:
                sql = "SELECT situacao, count(*) AS total_obras FROM obras GROUP BY 1 ORDER BY 2 DESC"
            else:
                sql = "SELECT count(*) AS total_paralisadas FROM obras WHERE situacao = 'Paralisada'"
            return sql, Usage(cost_usd=0.0006)
        if "mês" in q or "mes" in q:
            sql = "SELECT mes, sum(valor_pago) AS total_pago FROM despesas WHERE year(mes) = 2025 GROUP BY 1 ORDER BY 1"
        elif "órgãos" in q or "orgaos" in q:
            sql = "SELECT orgao_superior AS orgao, sum(valor_pago) AS total_pago FROM despesas WHERE year(mes) = 2024 GROUP BY 1 ORDER BY 2 DESC LIMIT 5"
        elif "unidades" in q:
            sql = "SELECT unidade_gestora, sum(valor_pago) AS total_pago FROM despesas GROUP BY 1 ORDER BY 2 DESC"
        else:
            sql = "SELECT sum(valor_pago) AS total_pago FROM despesas WHERE year(mes) = 2024"
        return sql, Usage(cost_usd=0.0006)

    def answer(self, question, sql, result: QueryResult, context="", prompt=None):
        return f"Resposta de demonstração (modelo falso): {len(result.rows)} linha(s).", True, Usage(cost_usd=0.0003)
