# Pergunte ao Orçamento

Ask a question in Portuguese about Brazilian federal spending ("Quais os 5 órgãos que
mais pagaram em 2024?") and get the number, a chart or a table, together with the path
that produced it: the SQL that ran, how many attempts it took and what it cost.

Under the page is a small agent: it writes SQL over 2.4 million rows of open data, runs
it, reads the database's error when it fails, fixes the query, and **stops after three
attempts**. The loop bound, the read-only SQL gate and the daily spend cap are the
engineering; the model is the easy part.

## Architecture

```
question
  │
  ├─▶ cache ── hit ─────────────────────────────▶ answer (costs nothing)
  ├─▶ per-visitor daily quota ── over ─────────▶ 429
  ├─▶ daily spend cap (reserve worst case) ─ over ▶ 503
  │
  └─▶ LangGraph
        classify ── out of scope ──────────────▶ "esse dado não está nesta base"
          │
        generate SQL ◀──────────────┐  error or empty result fed back
          │                          │
        validate (code) ─ rejected ──┤
          │                          │
        execute (read-only DuckDB) ─ error ─┘   at most 3 attempts, then give up
          │
        answer + chart choice (code)
```

Every question is one Langfuse trace (a span per graph node) with `status`,
`attempts` and `cost_usd` scores.

### Why the SQL gate is code

`backend/pergunte/sqlguard.py` parses the model's SQL with sqlglot before DuckDB sees
it. It accepts exactly one `SELECT` (CTEs allowed) over the `despesas` table and
rejects everything else: writes, a second statement, other tables, file readers
(`read_csv`, `glob`, string-literal tables), `ATTACH`, `COPY`, `PRAGMA`, and functions
that read the environment (`getenv`, `current_setting`). What passes runs on a
read-only connection with a 1,000-row cap and a 10-second timeout. A rejected query
counts as an attempt and its reason goes back to the model.

### Why the budget reserves before it calls

The page is public and every question is paid for. `backend/pergunte/guard.py` keeps a
daily cap (US$ 0.90, Brasília day). Each request **reserves its worst-case cost before
calling the model** and settles the real cost afterwards, so two requests near the cap
cannot both get through (`test_concurrent_reservations_respect_cap`). A model error
charges the full reservation rather than nothing.

### The data

"Despesas — execução" from Portal da Transparência (CGU): one CSV per month,
Latin-1, `;`-separated, decimal commas, 47 columns. Loaded months: January 2023 to
December 2025, 2,383,062 rows, 177 MB in DuckDB.

Things the data does that the model has to be told (`backend/pergunte/schema.md`):

- values are the month's movement, not a running balance, so a year is a sum of months;
- negative values are reversals and belong in the sum;
- committed, liquidated and paid are different phases. In November 2024, R$ 256.8 bn was
  paid against R$ 83.2 bn committed. "Gasto" means paid;
- names of agencies and spending elements are cut at about 45 characters in the
  source ("Serviços de Tecnologia da Informação e Com"), so filters use `LIKE`.

The portal pages sit behind a bot check; only the download server is used. That server
blocks bursts: after 36 consecutive downloads it answered 405 to everything. The loader
now pauses between files, skips loaded months and stops with a message.

## Evaluation

`backend/evals/golden.jsonl` has 40 questions: 34 with a hand-written reference SQL,
each run against the real database, and 6 that must be refused (salaries, tenders,
state budgets, the future, an unrelated question, an injection attempt).

Scoring is **execution accuracy**. The agent's result is compared with the reference
result by value. Column names and order don't matter, extra columns are allowed, and
row order matters only when the question asks for it. No LLM judge is involved.

```bash
cd backend
uv run python -m evals.run --model claude-haiku-5-5 --max-attempts 3
uv run python -m evals.run --model claude-haiku-5-5 --max-attempts none   # loop experiment
```

**Results: not run yet.** The eval needs an Anthropic API key, and none was available
when this was built. This section gets the numbers from `evals/report.md` once it runs,
and nothing else.

## Running it

```bash
cd backend
uv sync
uv run python -m pergunte.load --desde 2023-01      # downloads and loads the data
uv run pytest -q                                     # 78 tests, no API key needed
ANTHROPIC_API_KEY=... uv run uvicorn pergunte.api:app --port 8000
FAKE_LLM=1 uv run uvicorn pergunte.api:app --port 8000   # canned model, for UI work

cd ../web
npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev    # http://localhost:3200
```

Environment variables: see `.env.example`. `DAILY_CAP_USD` must stay below 1.00; the
code refuses to start otherwise.

## Known limits

- **One table, one source.** No salaries, contracts, revenues or state budgets.
- **2026 is not loaded yet**: the download server was blocking when the load ran.
- **Per-visitor quota is per IP**, hashed with a salt. It stops casual abuse, not a
  determined one; the daily cap is the real ceiling.
- **The answer sentence is written by the model** from the query result. The number
  shown above it and the table come from the database, not from the model.
