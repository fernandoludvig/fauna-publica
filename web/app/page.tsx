"use client";

import { useEffect, useState } from "react";
import { BarChart, LineChart } from "./Chart";
import { cell, compactBRL, fullBRL, isMoneyColumn } from "@/lib/format";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const MAX_CHARS = 300;

type Answer = {
  status: "ok" | "out_of_scope" | "failed";
  text: string;
  sql: string | null;
  attempts: number;
  columns: string[];
  rows: (string | number | null)[][];
  truncated: boolean;
  chart: "number" | "bar" | "line" | "table" | null;
  cost_usd: number;
  cached: boolean;
  answers_question: boolean;
};

type Meta = { baixado_em: string; periodo: { inicio: string; fim: string }; exemplos: string[] };

type State =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "answer"; answer: Answer; id: number }
  | { kind: "error"; message: string };

const ERRORS: Record<string, string> = {
  limite_diario_visitante: "Você chegou ao limite de perguntas de hoje. Volte amanhã.",
  teto_diario: "O site atingiu o limite de gasto de hoje com o modelo de IA. Perguntas que alguém já fez hoje continuam respondendo; perguntas novas voltam amanhã.",
  pergunta_invalida: `Escreva uma pergunta de até ${MAX_CHARS} caracteres.`,
};

export default function Home() {
  const [question, setQuestion] = useState("");
  const [state, setState] = useState<State>({ kind: "idle" });
  const [meta, setMeta] = useState<Meta | null>(null);

  useEffect(() => {
    fetch(`${API}/api/meta`).then((r) => r.json()).then(setMeta).catch(() => setMeta(null));
  }, []);

  async function submit(q: string) {
    const text = q.trim();
    if (!text) return;
    setQuestion(text);
    setState({ kind: "loading" });
    try {
      const r = await fetch(`${API}/api/ask`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ question: text }),
      });
      const body = await r.json();
      if (!r.ok) {
        setState({ kind: "error", message: ERRORS[body.error] ?? "Algo deu errado. Tente de novo." });
        return;
      }
      setState({ kind: "answer", answer: body, id: Date.now() });
    } catch {
      setState({ kind: "error", message: "Não consegui falar com o servidor. Tente de novo em instantes." });
    }
  }

  const periodo = meta ? `${meta.periodo.inicio.replace("-", "/")} a ${meta.periodo.fim.replace("-", "/")}` : "2023 em diante";

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col px-5 py-10">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight">Pergunte ao Orçamento</h1>
        <p className="mt-2 muted">Gastos do governo federal, mês a mês, de {periodo}. Pergunte em português e veja de onde veio a resposta.</p>
      </header>

      <form
        className="mt-8 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          submit(question);
        }}
      >
        <label htmlFor="q" className="sr-only">Sua pergunta</label>
        <input
          id="q"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          maxLength={MAX_CHARS}
          placeholder="Quanto o Ministério da Saúde pagou em 2024?"
          className="card min-w-0 flex-1 px-4 py-3 text-base outline-none focus:ring-2"
          style={{ ["--tw-ring-color" as string]: "var(--accent)" }}
        />
        <button
          type="submit"
          disabled={state.kind === "loading" || !question.trim()}
          className="rounded-xl px-5 py-3 font-medium text-white disabled:opacity-50"
          style={{ background: "var(--accent)" }}
        >
          {state.kind === "loading" ? "Pensando…" : "Perguntar"}
        </button>
      </form>

      {meta && (
        <div className="mt-4 flex flex-wrap gap-2" aria-label="Perguntas de exemplo">
          {meta.exemplos.map((ex) => (
            <button key={ex} type="button" onClick={() => submit(ex)} className="card px-3 py-1.5 text-sm muted hover:opacity-80">
              {ex}
            </button>
          ))}
        </div>
      )}

      <section className="mt-8 flex-1" aria-live="polite">
        {state.kind === "loading" && <p className="muted">Escrevendo a consulta e conferindo os números…</p>}
        {state.kind === "error" && <div className="card p-5">{state.message}</div>}
        {state.kind === "answer" && <AnswerCard key={state.id} answer={state.answer} />}
      </section>

      <footer className="mt-12 border-t pt-5 text-sm muted" style={{ borderColor: "var(--border)" }}>
        Dados abertos do Portal da Transparência (CGU), baixados em {meta?.baixado_em ?? "—"}. Projeto independente, sem vínculo oficial.
      </footer>
    </main>
  );
}

function AnswerCard({ answer }: { answer: Answer }) {
  const [showTable, setShowTable] = useState(answer.chart === "table");
  if (answer.status === "out_of_scope") {
    return <div className="card p-5">{answer.text}</div>;
  }
  if (answer.status === "failed") {
    return (
      <div className="card p-5">
        <p>{answer.text}</p>
        <HowIGotHere answer={answer} />
      </div>
    );
  }
  const single = answer.chart === "number";
  // the value column: the first numeric one (a label like "Ministério da Saúde" may come first)
  const heroIndex = single ? answer.rows[0].findIndex((v) => typeof v === "number") : -1;
  return (
    <div className="card space-y-5 p-5">
      {single && heroIndex >= 0 && (
        <p className="text-4xl font-semibold tabular-nums" title={fullBRL(answer.rows[0][heroIndex] as number)}>
          {isMoneyColumn(answer.columns[heroIndex]) ? compactBRL(answer.rows[0][heroIndex] as number) : String(answer.rows[0][heroIndex])}
        </p>
      )}
      <p className="text-lg leading-relaxed">{answer.text}</p>
      {answer.truncated && <p className="text-sm muted">Mostrando as primeiras 1.000 linhas.</p>}
      {!showTable && answer.chart === "bar" && <BarChart rows={answer.rows} label={answer.text} />}
      {!showTable && answer.chart === "line" && <LineChart rows={answer.rows} label={answer.text} />}
      {showTable && <DataTable answer={answer} />}
      {!single && answer.chart !== "table" && (
        <button type="button" className="text-sm underline muted" onClick={() => setShowTable(!showTable)}>
          {showTable ? "Ver gráfico" : "Ver tabela"}
        </button>
      )}
      <HowIGotHere answer={answer} />
    </div>
  );
}

function DataTable({ answer }: { answer: Answer }) {
  return (
    <div className="max-h-96 overflow-auto">
      <table className="w-full text-sm">
        <thead>
          <tr>
            {answer.columns.map((c) => (
              <th key={c} className="sticky top-0 py-1.5 pr-4 text-left font-medium muted" style={{ background: "var(--surface)" }}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {answer.rows.map((r, i) => (
            <tr key={i} className="border-t" style={{ borderColor: "var(--grid)" }}>
              {r.map((v, j) => (
                <td key={j} className={`py-1.5 pr-4 ${typeof v === "number" ? "tabular-nums" : ""}`}>{cell(v, answer.columns[j])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function HowIGotHere({ answer }: { answer: Answer }) {
  const tries = answer.attempts === 1 ? "1 tentativa" : `${answer.attempts} tentativas`;
  const cost = answer.cached ? "resposta em cache, sem custo" : `US$ ${answer.cost_usd.toFixed(4)}`;
  return (
    <details className="text-sm">
      <summary className="cursor-pointer muted">Como cheguei aqui · {tries} · {cost}</summary>
      <pre className="mt-3 overflow-x-auto rounded-lg p-3 text-xs" style={{ background: "var(--page)" }}>{answer.sql ?? "Nenhuma consulta foi executada."}</pre>
    </details>
  );
}
