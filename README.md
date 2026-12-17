# Fauna Pública (Tuca + Pinta)

## Demo

![Fauna Pública — home](docs/fauna_publica_dark_home.png)

![Fauna Pública — result](docs/fauna_publica_dark_result.png)

[Watch the 47-second demo](docs/fauna-publica-demo.mp4)

**Live: https://fauna-publica.vercel.app** (API on Render's free tier: the first question after a quiet spell can take up to a minute while the server wakes up.)

**Fauna Pública** brings together two read-only text-to-SQL agents over Brazilian federal open data, with full **Portuguese and English (PT/EN)** support:

- **Tuca** (toucan chick with a magnifying glass, `web/public/tuca*.webp`) — federal budget execution (`despesas`, 3.1M rows, Jan/2023–Nov/2026, Portal da Transparência/CGU).
- **Pinta** (jaguar cub with a hard hat and clipboard, `web/public/onca*.webp`, backend agent key `onca`) — stalled Brazilian federal public works (`Obrasgov` public API): all 856 currently stalled works (`situacao = 'Paralisada'`), full stoppage history (7,297 records), municipalities, physical progress, and linked commitments (*empenhos*).

A reception router (`LLM.route`) dispatches questions automatically between **Tuca**, **Pinta**, or **out of scope**, or visitors can pick an agent directly in the UI (or click either mascot). Every answer returns the number, a neutral explanation, a chart or table, and the exact SQL, attempts, and cost.

Under each agent is the same bounded LangGraph loop: write DuckDB SQL, validate it in code (`sqlguard` per-agent table allowlist), execute read-only, feed errors back, and **stop after three attempts**. The loop bound, the read-only SQL gate, and the daily spend cap are the engineering; the model is the easy part.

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
November 2026 (47 months), 3,092,018 rows, 232 MB in DuckDB. December 2026 is not
published yet.

Things the data does that the model has to be told (`backend/pergunte/schema.md`):

- values are the month's movement, not a running balance, so a year is a sum of months;
- negative values are reversals and belong in the sum;
- committed, liquidated and paid are different phases. In November 2024, R$ 256.8 bn was
  paid against R$ 83.2 bn committed. "Gasto" means paid;
- names of agencies and spending elements are cut at about 45 characters in the
  source ("Serviços de Tecnologia da Informação e Com"), so filters use `LIKE`.

The portal pages sit behind a bot check; only the download server is used. That server
blocks bursts: after 36 consecutive downloads it answered 405 to everything. The loader
now pauses between files, skips loaded months and stops with a message. The 2026 months
went in on a second run, once the block had lifted.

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

With `LANGFUSE_*` set, `--langfuse-dataset` creates the dataset `golden` (40 items) in
Langfuse and scores every eval trace with `execution_accuracy`, next to the `status`,
`attempts` and `cost_usd` scores that every question gets, in production too.

### Results

Claude Haiku 5.5, effort `low`, at most 3 SQL attempts, on the January 2023 to
November 2026 data, run on 2026-12-16 (`backend/evals/report.md`):

| | |
|---|---|
| Execution accuracy | **39/40** |
| SQL attempts per in-scope question | 1.0 on average, never more than 1 |
| Cost | US$ 0.014 for the 40 questions, US$ 0.00035 per question |
| p50 latency | 3.5 s |

Haiku was enough, so Sonnet was not tested.

**The one failure is always an amendment filter, and the question varies between runs.**
On the 2023–2025 data the miss was Q28: the model filtered with
`autor_emenda LIKE '%emenda%'`, which also matches the literal `SEM EMENDA`. It said the
number did not match the question and marked the result as not answering it, so the
page hid the R$ 215.9 bn. On the current data it was Q25: it filtered with
`LIKE '%/ emenda%'` and warned the total might be undercounted. Each run gets 39/40, but
run-to-run variance moves the miss to a different question. The data dictionary was not
edited to fix these cases: a fix made on the test set would make the 39/40 a trained
number.

**Labels revised after the first run.** The first run scored 37/40
(`report-before-label-revision.md`). All three failures were one ambiguity. Rows with
`autor_emenda = 'Informação do autor não disponível'` have no author code, like
`SEM EMENDA`. They add up to R$ 8.3 mn out of R$ 84.8 bn in amendments, and the data
cannot say whether they count as amendments. Every amendment case now accepts both
readings, and the reason is recorded in `label_revision`. The agent's prompt did not
change because of it.

### The loop experiment found no loop

The design called for running the graph without the attempt cap, showing a runaway
loop in the traces, and then the fix. Six stress questions look answerable but ask for
data the table doesn't have: a supplier's CNPJ, a commitment number, salaries, tenders,
a city's own budget, and February 2026 (`evals/stress.jsonl`).

With the cap removed (ceiling 15) and with the cap at 3, the result was the same.
Five were refused as out of scope. February 2026 took 2 attempts. **No question needed
more than 2 attempts in any run, so the cap never fired.** It stays in the graph as a
ceiling on what one question can cost.

### What the live runs changed

The tests were green before the first real call. The real runs and a fresh-context
review of the branch still found these, each pinned by a test now:

1. **`SUMMARIZE '<path>'` read files from the server.** sqlglot keeps the path as a
   literal, so no table check saw it. Found by the review. The gate now rejects
   `SUMMARIZE`, `DESCRIBE`, `PRAGMA` and raw commands. Behind it, the connection runs with
   `enable_external_access = false`, extension autoload off and settings locked, so a
   bypass of the parser still cannot reach a file or the network.
2. **Told the result was empty, the model added `OR TRUE`.** Asked about February 2026,
   the empty result went back to the model as "check your filters", and the next attempt
   widened the filter until every row matched. The gate now rejects always-true `OR`
   branches. The feedback now says an empty result outside the loaded period is
   correct, and that filters must not be dropped to get rows.
3. **Answering a different question.** Asked about a commitment number the table doesn't
   have, the agent answered with the ministry's total and said so in the sentence, but
   the page would have shown R$ 547.6 bn as the answer. The answer step now returns
   `answers_question`. When it is false the page shows only the sentence, and the
   result is not cached. Individual identifiers (commitment number, CNPJ, supplier) were
   added to the out-of-scope list.
4. **"No records for February 2026" instead of "the data ends in December 2025".** The
   loaded period now reaches both the SQL step and the answer step.
5. **The comparator rejected a correct answer** that returned the year as text
   (`"2023"`) where the reference returned an integer.

The review also found that a forged `X-Forwarded-For` reset the per-visitor quota,
that the budget reservation was below the real worst case (US$ 0.006 reserved against
up to US$ 0.012), and that the cap was not atomic across worker processes. All three
are fixed with tests.

## Pinta (`onca`) — Stalled Federal Public Works

**v1 scope:** all **856 currently stalled** federal public works (`situacao = 'Paralisada'`, Obrasgov), their full stoppage/cancellation history (7,297 records), municipalities, physical progress, and linked commitments (*empenhos*). Actual payment cross-joins (`pagamentos_obra`) are wired end-to-end in code and planned for v2 (exploring the free Portal da Transparência API as a lighter alternative to daily ZIP downloads); in v1, Pinta transparently answers *"o valor pago ainda não está disponível nesta versão"* without showing misleading zeros.

### Sources & tables

1. **Obrasgov public API** (`https://api-publica.obrasgov.gestao.gov.br/obras`, no key, daily updates, `pagina` 1-based, `tamanho_da_pagina` up to 100):
   - Loaded via resumable CLI `uv run python -m pergunte.obras_load --db data/orcamento.duckdb --apenas-paralisadas` (or without the flag for all 156,930 works) into:
     `obras`, `obras_municipios`, `paralisacoes`, `execucao_fisica` (latest per work), `empenhos_obra`, and `obras_carga`.
   - Note: the legacy `api.obrasgov.gestao.gov.br` endpoint sits behind a Cloudflare challenge and is never used.
2. **CGU daily expense ZIPs (optional / v2)** (`.../saida/despesas/AAAAMMDD_Despesas.zip`, Jan/2023–Nov/2026):
   - Supported via resumable CLI `uv run python -m pergunte.pagamentos_load --db data/orcamento.duckdb --desde 2023-01-01 --ate 2026-11-30` (5 s pause, stops cleanly on 403/405/429 and resumes from `pagamentos_carga`).
   - Joins `Código Empenho` (`ug = codigo[:6]`, `numero = codigo[11:]`) against `empenhos_obra`, storing only matching rows in `pagamentos_obra` and `empenhos_cgu`.

### Traps & mandatory coverage rule (`backend/pergunte/schema_onca.md`)

- **`eixos_tipos` is wrong on many FNDE works:** schools appear tagged as *"Infraestrutura Hídrica, Portos, Hidrovia / Dragagem"*. Area classification filters by `orgao` and `nome`, not `eixo`/`tipo`.
- **"Paralisada agora" vs. "já foi paralisada":** currently stalled = `obras.situacao = 'Paralisada'`; ever stalled = present in `paralisacoes`.
- **Multiple municipalities / rows per work:** never sum `obras.valor_previsto` after joining `obras_municipios`, `paralisacoes`, `empenhos_obra`, or `pagamentos_obra` without deduplicating by `obras.id`.
- **Mandatory payment coverage:** whenever `pagamentos_obra` is populated, every payment total must include `obras_com_pagamento`, `total_obras`, and the CGU payment window (Jan/2023–Nov/2026). Answers stay strictly neutral and descriptive (no accusations, no personal data / CPF).

### Onça & router evaluations

- `backend/evals/golden_onca.jsonl` — 38 cases (24 Obrasgov SQL + 8 `pagamentos_obra` cross-joins with coverage + 6 out-of-scope).
- `backend/evals/router.jsonl` — 21 cases across `tuca`, `onca`, and `fora`.

```bash
cd backend
uv run --env-file .env python -m evals.run --agente onca --max-attempts 3
uv run --env-file .env python -m evals.run --router
```

*(Live LLM eval runs require `ANTHROPIC_API_KEY` and a populated DuckDB with Obrasgov + CGU payments loaded.)*

## Running it

```bash
cd backend
uv sync
uv run python -m pergunte.load --desde 2023-01                          # Tuca monthly expenses
uv run python -m pergunte.obras_load --db data/orcamento.duckdb         # Onça Obrasgov tables
uv run python -m pergunte.pagamentos_load --db data/orcamento.duckdb    # CGU daily obra payments
uv run python -m pergunte.bootstrap export --db data/orcamento.duckdb --out data/release
uv run pytest -q                                                        # offline unit + integration tests
ANTHROPIC_API_KEY=... uv run uvicorn pergunte.api:app --port 8000
FAKE_LLM=1 uv run uvicorn pergunte.api:app --port 8000                  # canned model, for UI work

cd ../web
npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev                   # http://localhost:3200
```

Environment variables: see `.env.example`. `DAILY_CAP_USD` must stay below 1.00; the
code refuses to start otherwise.

## Known limits

- **Not every obra empenho appears in the CGU daily files** (8 of 26 in the Dec 3, 2024 sample test were absent, including 6 from UG 120195; documented as a coverage limit).
- **Many obras have no linked empenho in Obrasgov** (1 of 3 in initial sampling), so payment totals always display exact coverage (*"pagamentos encontrados para X de Y obras"*).
- **Payments before January 2023 are excluded** (CGU daily payment window starts in Jan/2023).
- **Work sector/area is inferred from `orgao` and `nome`**, because official `eixos_tipos` mislabels many FNDE schools.
- **Render's free tier sleeps after inactivity**, resetting the in-container SQLite daily spend counter on restart (keep a hard monthly spend cap in the Anthropic Console).
- **December 2026 monthly expenses are not published yet.** Run the loader again when published; it only downloads missing months.
- **Per-visitor quota is per IP**, hashed with a salt. It stops casual abuse, not a determined one; the daily cap is the real ceiling.
- **The answer sentence is written by the model** from the query result. The number shown above it and the table come from the database, not from the model.
- **Whether a result answers the question is the model's own judgement** (`answers_question`). It caught every substitution seen so far, but nothing in code checks it.
