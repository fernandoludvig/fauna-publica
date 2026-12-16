"""Execution accuracy: does the agent's result hold the same answer as the reference SQL's?

Column names and order don't matter (each reference column must match a distinct column of the
agent's result, by values); extra columns in the agent's result are allowed; row order matters
only when the question asks for an order.
"""

import re
from datetime import date
from decimal import Decimal
from itertools import permutations

from pergunte.sqlguard import QueryResult


def _norm(v, decimals: int):
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float, Decimal)):
        return round(float(v), decimals) + 0.0  # + 0.0 turns -0.0 into 0.0
    if isinstance(v, date):
        return v.strftime("%Y-%m")
    if isinstance(v, str):
        s = v.strip()
        if len(s) == 10 and s[4] == "-" and s[7] == "-":  # "2024-11-01" == "2024-11"
            return s[:7]
        if re.fullmatch(r"-?\d+(\.\d+)?", s):  # a year or amount cast to text by the agent
            return round(float(s), decimals) + 0.0
        return s
    return v


def compare(expected: QueryResult, got: QueryResult, ordered: bool, decimals: int = 2) -> bool:
    if len(expected.rows) != len(got.rows):
        return False
    exp_rows = [[_norm(v, decimals) for v in r] for r in expected.rows]
    got_rows = [[_norm(v, decimals) for v in r] for r in got.rows]
    n_exp, n_got = len(expected.columns), len(got.columns)
    if n_got < n_exp:
        return False

    def column(rows, i):
        return sorted(map(repr, (r[i] for r in rows)))

    exp_cols = [column(exp_rows, i) for i in range(n_exp)]
    got_cols = [column(got_rows, j) for j in range(n_got)]
    candidates = [[j for j in range(n_got) if got_cols[j] == exp_cols[i]] for i in range(n_exp)]
    if any(not c for c in candidates):
        return False

    # shortcut: result sets here have a handful of columns, so trying assignments is cheap
    for mapping in permutations(range(n_got), n_exp):
        if any(mapping[i] not in candidates[i] for i in range(n_exp)):
            continue
        projected = [[r[j] for j in mapping] for r in got_rows]
        if ordered and projected == exp_rows:
            return True
        if not ordered and sorted(map(repr, projected)) == sorted(map(repr, exp_rows)):
            return True
    return False
