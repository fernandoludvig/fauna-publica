"""Run the golden set against the agent and write evals/report.md.

    python -m evals.run --model claude-haiku-5-5 [--max-attempts 3|none] [--limit N]
                        [--min-accuracy 0.8] [--report evals/report.md] [--langfuse-dataset]

Every run calls the real API and costs money (US$ ~0.002 per question on Haiku).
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
from pergunte.graph import AskResult, ask, build_graph
from pergunte.sqlguard import QueryResult, run_query

ROOT = Path(__file__).parents[1]
GOLDEN = ROOT / "evals" / "golden.jsonl"


def load_golden(path: Path = GOLDEN) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def score_case(case: dict, result: AskResult, db_path: Path) -> bool:
    if case.get("expect") == "measure_only":  # stress cases: we record attempts and cost, not correctness
        return True
    if case.get("expect") == "out_of_scope":
        return result.status == "out_of_scope"
    if result.status != "ok":
        return False
    got = QueryResult(columns=result.columns, rows=[tuple(r) for r in result.rows], truncated=result.truncated)
    # also_accept_sql: a second reading the data cannot rule out (see label_revision on the case)
    references = [case["reference_sql"], *case.get("also_accept_sql", [])]
    return any(compare(run_query(sql, db_path), got, ordered=case.get("ordered", False)) for sql in references)


def _write_report(path: Path, model: str, max_attempts, rows: list[dict]) -> dict:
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
        f"# Eval report — {model}, max attempts {max_attempts}",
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


def main(argv: list[str] | None = None) -> int:
    from pergunte.llm import ClaudeLLM

    p = argparse.ArgumentParser()
    p.add_argument("--model", default="claude-haiku-5-5")
    p.add_argument("--max-attempts", default="3", help="an integer, or 'none' for no cap (safety ceiling 15)")
    p.add_argument("--limit", type=int)
    p.add_argument("--cases", type=Path, default=GOLDEN)
    p.add_argument("--min-accuracy", type=float, default=0.0)
    p.add_argument("--db", type=Path, default=ROOT / "data" / "orcamento.duckdb")
    p.add_argument("--report", type=Path, default=ROOT / "evals" / "report.md")
    p.add_argument("--langfuse-dataset", action="store_true", help="link each run to an item of the Langfuse dataset 'golden'")
    args = p.parse_args(argv)

    max_attempts = None if args.max_attempts == "none" else int(args.max_attempts)
    cases = load_golden(args.cases)[: args.limit]
    graph = build_graph(ClaudeLLM(model=args.model), args.db, max_attempts=max_attempts)
    run_name = f"{args.model}-cap{args.max_attempts}-{datetime.now():%Y%m%d-%H%M}"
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
        ok = score_case(case, result, args.db)
        tracing.score(trace_id, status=result.status, attempts=result.attempts, cost_usd=result.cost_usd)
        if args.langfuse_dataset and trace_id:
            _link_run(case["id"], trace_id, run_name, ok)
        rows.append({"id": case["id"], "question": case["question"], "pass": ok, "status": result.status,
                     "attempts": result.attempts, "cost_usd": result.cost_usd, "latency_s": latency,
                     "text": result.text, "sql": result.sql})
        print(f"{case['id']} {'PASS' if ok else 'FAIL'} {result.status} attempts={result.attempts} ${result.cost_usd:.5f}", flush=True)

    summary = _write_report(args.report, args.model, args.max_attempts, rows)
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

    # shortcut: Langfuse 5 dropped dataset_run_items; the trace carries the item and run in a score
    # comment. Move to its experiments API if runs need side-by-side comparison in the UI.
    get_client().create_score(trace_id=trace_id, name="execution_accuracy", value=1.0 if ok else 0.0,
                              comment=f"dataset=golden item={item_id} run={run_name}")


if __name__ == "__main__":
    sys.exit(main())
