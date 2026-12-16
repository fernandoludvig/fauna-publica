"""Run the golden set against an agent or the reception router and write a markdown report.

    python -m evals.run --model claude-haiku-5-5 [--agente tuca|onca] [--max-attempts 3|none]
    python -m evals.run --router --model claude-haiku-5-5

Every live run calls the real API and costs money (US$ ~0.002 per question on Haiku).
"""

import argparse
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

from evals.compare import compare
from pergunte import tracing
from pergunte.agents import AGENTS
from pergunte.graph import AskResult, ask, build_graph
from pergunte.sqlguard import DEFAULT_ALLOWED_TABLES, QueryResult, run_query

ROOT = Path(__file__).parents[1]
GOLDEN = ROOT / "evals" / "golden.jsonl"
GOLDEN_ONCA = ROOT / "evals" / "golden_onca.jsonl"
ROUTER_CASES = ROOT / "evals" / "router.jsonl"


def load_golden(path: Path = GOLDEN) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def score_case(
    case: dict,
    result: AskResult,
    db_path: Path,
    allowed_tables: frozenset[str] = DEFAULT_ALLOWED_TABLES,
) -> bool:
    if case.get("expect") == "measure_only":  # stress cases: we record attempts and cost, not correctness
        return True
    if case.get("expect") == "out_of_scope":
        return result.status == "out_of_scope"
    if result.status != "ok":
        return False
    got = QueryResult(columns=result.columns, rows=[tuple(r) for r in result.rows], truncated=result.truncated)
    # also_accept_sql: a second reading the data cannot rule out (see label_revision on the case)
    references = [case["reference_sql"], *case.get("also_accept_sql", [])]
    return any(
        compare(run_query(sql, db_path, allowed_tables=allowed_tables), got, ordered=case.get("ordered", False))
        for sql in references
    )


def _write_report(path: Path, model: str, max_attempts, rows: list[dict], title_prefix: str = "Eval report") -> dict:
    n = len(rows)
    passed = sum(r["pass"] for r in rows)
    attempts = [r["attempts"] for r in rows if r["status"] != "out_of_scope"]
    summary = {
        "model": model,
        "max_attempts": max_attempts,
        "questions": n,
        "accuracy": passed / n if n else 0.0,
        "mean_attempts": statistics.mean(attempts) if attempts else 0.0,
        "max_attempts_used": max(attempts) if attempts else 0,
        "cost_total_usd": sum(r["cost_usd"] for r in rows),
        "cost_per_question_usd": sum(r["cost_usd"] for r in rows) / n if n else 0.0,
        "p50_latency_s": statistics.median(r["latency_s"] for r in rows) if rows else 0.0,
    }
    lines = [
        f"# {title_prefix} — {model}, max attempts {max_attempts}",
        "",
        f"Run: {datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"- **Execution accuracy: {passed}/{n} ({summary['accuracy']:.0%})**",
        f"- Mean SQL attempts (in-scope questions): {summary['mean_attempts']:.2f} (max {summary['max_attempts_used']})",
        f"- Cost: US$ {summary['cost_total_usd']:.4f} total, US$ {summary['cost_per_question_usd']:.5f} per question",
        f"- p50 latency: {summary['p50_latency_s']:.1f} s",
        "",
        "| id | pass | status | attempts | cost US$ | latency s | question |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['id']} | {'✅' if r['pass'] else '❌'} | {r['status']} | {r['attempts']} | {r['cost_usd']:.5f} | {r['latency_s']:.1f} | {r['question']} |"
        )
    failures = [r for r in rows if not r["pass"]]
    if failures:
        lines += ["", "## Failures", ""]
        for r in failures:
            lines += [f"### {r['id']} — {r['question']}", "", f"Status: {r['status']}. Answer: {r['text']}", "", "```sql", r["sql"] or "-", "```", ""]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def run_router_eval(llm, cases: list[dict], report_path: Path, model: str = "claude-haiku-5-5") -> dict:
    rows = []
    for case in cases:
        t0 = time.perf_counter()
        try:
            got, usage = llm.route(case["question"])
            cost = usage.cost_usd
        except Exception as e:
            got, cost = f"error: {e}", 0.0
        latency = time.perf_counter() - t0
        ok = got == case["expect"]
        rows.append(
            {
                "id": case["id"],
                "question": case["question"],
                "expect": case["expect"],
                "got": got,
                "pass": ok,
                "cost_usd": cost,
                "latency_s": latency,
            }
        )
        print(f"{case['id']} {'PASS' if ok else 'FAIL'} expect={case['expect']} got={got} ${cost:.5f}", flush=True)

    n = len(rows)
    passed = sum(r["pass"] for r in rows)
    summary = {
        "model": model,
        "questions": n,
        "accuracy": passed / n if n else 0.0,
        "cost_total_usd": sum(r["cost_usd"] for r in rows),
        "p50_latency_s": statistics.median(r["latency_s"] for r in rows) if rows else 0.0,
    }
    lines = [
        f"# Router eval report — {model}",
        "",
        f"Run: {datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"- **Routing accuracy: {passed}/{n} ({summary['accuracy']:.0%})**",
        f"- Cost: US$ {summary['cost_total_usd']:.4f} total",
        f"- p50 latency: {summary['p50_latency_s']:.2f} s",
        "",
        "| id | pass | expect | got | cost US$ | question |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['id']} | {'✅' if r['pass'] else '❌'} | {r['expect']} | {r['got']} | {r['cost_usd']:.5f} | {r['question']} |"
        )
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    from pergunte.llm import ClaudeLLM

    p = argparse.ArgumentParser()
    p.add_argument("--model", default="claude-haiku-5-5")
    p.add_argument("--agente", choices=sorted(AGENTS), default="tuca")
    p.add_argument("--router", action="store_true", help="evaluate the reception router instead of a single agent")
    p.add_argument("--max-attempts", default="3", help="an integer, or 'none' for no cap (safety ceiling 15)")
    p.add_argument("--limit", type=int)
    p.add_argument("--cases", type=Path, default=None)
    p.add_argument("--min-accuracy", type=float, default=0.0)
    p.add_argument("--db", type=Path, default=ROOT / "data" / "orcamento.duckdb")
    p.add_argument("--report", type=Path, default=None)
    p.add_argument("--langfuse-dataset", action="store_true", help="link each run to an item of the Langfuse dataset 'golden'")
    args = p.parse_args(argv)

    llm = ClaudeLLM(model=args.model)

    if args.router:
        cases_path = args.cases or ROUTER_CASES
        report_path = args.report or (ROOT / "evals" / "report_router.md")
        cases = load_golden(cases_path)[: args.limit]
        summary = run_router_eval(llm, cases, report_path, model=args.model)
        print(json.dumps(summary, indent=2))
        return 0 if summary["accuracy"] >= args.min_accuracy else 1

    agent = AGENTS[args.agente]
    cases_path = args.cases or (GOLDEN_ONCA if args.agente == "onca" else GOLDEN)
    report_path = args.report or (ROOT / "evals" / ("report_onca.md" if args.agente == "onca" else "report.md"))
    max_attempts = None if args.max_attempts == "none" else int(args.max_attempts)
    cases = load_golden(cases_path)[: args.limit]
    graph = build_graph(llm, args.db, agent=agent, max_attempts=max_attempts)
    run_name = f"{args.agente}-{args.model}-cap{args.max_attempts}-{datetime.now():%Y%m%d-%H%M}"
    if args.langfuse_dataset:
        _sync_dataset(cases)

    rows = []
    for case in cases:
        trace_id, callbacks = tracing.new_trace()
        t0 = time.perf_counter()
        try:
            result = ask(graph, case["question"], callbacks=callbacks)
        except Exception as e:  # a refusal or API error is a failed case, not a crashed run
            result = AskResult("failed", f"error: {e}", None, 0, [], [], False, None, 0.0)
        latency = time.perf_counter() - t0
        ok = score_case(case, result, args.db, allowed_tables=agent.tables)
        tracing.score(trace_id, status=result.status, attempts=result.attempts, cost_usd=result.cost_usd)
        if args.langfuse_dataset and trace_id:
            _link_run(case["id"], trace_id, run_name, ok)
        rows.append({"id": case["id"], "question": case["question"], "pass": ok, "status": result.status,
                     "attempts": result.attempts, "cost_usd": result.cost_usd, "latency_s": latency,
                     "text": result.text, "sql": result.sql})
        print(f"{case['id']} {'PASS' if ok else 'FAIL'} {result.status} attempts={result.attempts} ${result.cost_usd:.5f}", flush=True)

    title = f"Eval report ({agent.nome})" if args.agente != "tuca" else "Eval report"
    summary = _write_report(report_path, args.model, args.max_attempts, rows, title_prefix=title)
    print(json.dumps(summary, indent=2))
    if tracing.enabled():
        from langfuse import get_client

        get_client().flush()
    return 0 if summary["accuracy"] >= args.min_accuracy else 1


def _sync_dataset(cases: list[dict]) -> None:
    from langfuse import get_client

    lf = get_client()
    lf.create_dataset(name="golden")
    for c in cases:
        lf.create_dataset_item(dataset_name="golden", id=c["id"], input={"question": c["question"]},
                               expected_output={"reference_sql": c.get("reference_sql"), "expect": c.get("expect", "answer")})


def _link_run(item_id: str, trace_id: str, run_name: str, ok: bool) -> None:
    from langfuse import get_client

    # shortcut: each eval trace gets an execution_accuracy score, but runs are not linked to dataset items
    # (Langfuse 5 moved that to its experiments API). Wire run_experiment if side-by-side runs are needed.
    get_client().create_score(trace_id=trace_id, name="execution_accuracy", value=1.0 if ok else 0.0)


if __name__ == "__main__":
    sys.exit(main())
