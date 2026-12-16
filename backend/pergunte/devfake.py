"""A canned model for running the site locally without an API key (FAKE_LLM=1). Never used in production."""

from pergunte.llm import Usage
from pergunte.sqlguard import QueryResult


class DevFakeLLM:
    def classify(self, question, prompt=None):
        q = question.lower()
        return ("salário" not in q and "capital" not in q), "", Usage(cost_usd=0.0004)

    def generate_sql(self, question, schema, previous, prompt=None):
        q = question.lower()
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
        return f"Resposta de demonstração (modelo falso): {len(result.rows)} linha(s), valor pago.", True, Usage(cost_usd=0.0003)
