from pergunte.llm import Usage


class FakeLLM:
    def __init__(self, in_scope=True, sqls=(), answer_text="R$ 10,00 pagos (valor pago, nov/2024).", cost=0.001, answers_question=True):
        self.in_scope = in_scope
        self.sqls = list(sqls)
        self.answer_text = answer_text
        self.cost = cost
        self.answers_question = answers_question
        self.generate_calls: list[list[tuple[str, str]]] = []
        self.answer_calls: list[tuple[str, str, object]] = []
        self.schemas: list[str] = []
        self.answer_contexts: list[str] = []

    def classify(self, question):
        return self.in_scope, "" if self.in_scope else "fora da base", Usage(cost_usd=self.cost)

    def generate_sql(self, question, schema, previous):
        self.generate_calls.append(list(previous))
        self.schemas.append(schema)
        return self.sqls[len(self.generate_calls) - 1], Usage(cost_usd=self.cost)

    def answer(self, question, sql, result, context=""):
        self.answer_calls.append((question, sql, result))
        self.answer_contexts.append(context)
        return self.answer_text, self.answers_question, Usage(cost_usd=self.cost)
