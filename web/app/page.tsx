"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import {
  AlertCircle, ArrowLeft, ArrowUp, ArrowUpRight, BarChart3, Check, ChevronDown, ChevronUp, Copy,
  ExternalLink, HelpCircle, Info, Loader2, Moon, Search, Sun, Table as TableIcon, Terminal,
} from "lucide-react";
import { BarChart, LineChart } from "./Chart";
import { Tuca, preloadTucaAssets, type TucaMood } from "./Tuca";
import { cell, compactBRL, fullBRL, isMoneyColumn } from "@/lib/format";

const API =
  process.env.NEXT_PUBLIC_API_URL ??
  (process.env.NODE_ENV === "production" ? "https://pergunte-ao-orcamento-api.onrender.com" : "http://localhost:8000");
const REPO = "https://github.com/fernandoludvig/pergunte-ao-orcamento";
const MAX_CHARS = 300;
const MAX_ATTEMPTS = 3;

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

type Meta = {
  baixado_em: string;
  periodo: { inicio: string; fim: string };
  registros: number;
  exemplos: { categoria: string; pergunta: string }[];
};

type State =
  | { kind: "idle" }
  | { kind: "loading"; question: string }
  | { kind: "answer"; question: string; answer: Answer; id: number }
  | { kind: "error"; question: string; message: string };

const ERRORS: Record<string, string> = {
  limite_diario_visitante: "Você chegou ao limite de perguntas de hoje. Volte amanhã.",
  teto_diario: "O site atingiu o limite diário de uso da IA. Perguntas já respondidas hoje continuam funcionando; novas voltam amanhã.",
  pergunta_invalida: `Escreva uma pergunta de até ${MAX_CHARS} caracteres.`,
};

const POKE_LINES = [
  "Lupa pronta! O que vamos investigar hoje?",
  "Haha, faz cócegas nas penas!",
  "Me pergunte sobre saúde, educação ou investimentos.",
  "Consulto milhões de registros do Portal da Transparência.",
];

const LOADING_STEPS = [
  "Lendo sua pergunta e ajustando a lupa…",
  "Gerando a consulta SQL…",
  "Validando e conferindo os números…",
  "Organizando a resposta…",
];

const mes = (v: string) => v.replace("-", "/");
const milhoes = (n: number) => `${(n / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} milhões`;

function headerMoodFor(state: State): TucaMood {
  if (state.kind === "loading") return "thinking";
  if (state.kind === "error") return "confused";
  if (state.kind === "answer") {
    if (state.answer.status !== "ok" || !state.answer.answers_question) return "confused";
    return "eureka";
  }
  return "idle";
}

export default function Home() {
  const [state, setState] = useState<State>({ kind: "idle" });
  const [meta, setMeta] = useState<Meta | null>(null);

  // Interactive hero mascot awareness
  const [inputFocused, setInputFocused] = useState(false);
  const [draftLength, setDraftLength] = useState(0);
  const [hoveringExample, setHoveringExample] = useState(false);
  const [hoveringTuca, setHoveringTuca] = useState(false);
  const [pokeMessage, setPokeMessage] = useState<string | null>(null);

  useEffect(() => {
    fetch(`${API}/api/meta`).then((r) => r.json()).then(setMeta).catch(() => setMeta(null));
    preloadTucaAssets();
  }, []);

  useEffect(() => {
    if (!pokeMessage) return;
    const t = window.setTimeout(() => setPokeMessage(null), 2600);
    return () => window.clearTimeout(t);
  }, [pokeMessage]);

  async function submit(q: string) {
    const question = q.trim();
    if (!question) return;
    setInputFocused(false);
    setHoveringExample(false);
    setPokeMessage(null);
    setState({ kind: "loading", question });
    window.scrollTo({ top: 0 });
    try {
      const r = await fetch(`${API}/api/ask`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ question }),
      });
      const body = await r.json();
      if (!r.ok) {
        setState({ kind: "error", question, message: ERRORS[body.error] ?? "Algo deu errado. Tente de novo." });
        return;
      }
      setState({ kind: "answer", question, answer: body, id: Date.now() });
    } catch {
      setState({ kind: "error", question, message: "Não consegui falar com o servidor. Tente de novo em instantes." });
    }
  }

  const periodo = meta ? `${mes(meta.periodo.inicio)} a ${mes(meta.periodo.fim)}` : "2023 em diante";
  const loading = state.kind === "loading";

  const isAttentive = inputFocused || draftLength > 0 || hoveringExample;
  const heroMood: TucaMood = isAttentive ? "curious" : "idle";
  const heroLookAt = isAttentive ? "down" : "default";

  let speechKey = "default";
  let speechText = "Oi! Pergunte onde o dinheiro público foi parar.";

  if (pokeMessage) {
    speechKey = pokeMessage;
    speechText = pokeMessage;
  } else if (hoveringTuca) {
    speechKey = "hover";
    speechText = "Opa! Pode clicar em mim ou mandar sua pergunta.";
  } else if (hoveringExample) {
    speechKey = "example";
    speechText = "Boa escolha! Clique para eu abrir a lupa.";
  } else if (draftLength > 0) {
    speechKey = "typing";
    speechText = "Aperte Enter que eu busco nos dados.";
  } else if (inputFocused) {
    speechKey = "focus";
    speechText = "Tô ouvindo — o que você quer investigar?";
  }

  function handleHeroPoke(count: number, mood: TucaMood) {
    if (mood === "confused") {
      setPokeMessage("Ei, calma aí que eu fico tonto! 😅");
      return;
    }
    setPokeMessage(POKE_LINES[(count - 1) % POKE_LINES.length]);
  }

  return (
    <div className="flex min-h-dvh flex-col bg-background text-foreground">
      <header className="sticky top-0 z-40 bg-background/85 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-5xl items-center justify-between px-4 sm:h-16 sm:px-6">
          <button
            type="button"
            onClick={() => setState({ kind: "idle" })}
            className="flex items-center gap-2.5 rounded-full py-1 pr-2 text-left transition-opacity hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            aria-label="Ir para a página inicial"
          >
            <Tuca size={34} mood={headerMoodFor(state)} />
            <span className="text-[15px] font-bold tracking-tight">Tuca</span>
          </button>
          <div className="flex items-center gap-1">
            <a
              href={REPO}
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground sm:text-sm"
            >
              <span>Código</span>
              <ExternalLink className="size-3.5" aria-hidden="true" />
              <span className="sr-only">(abre em nova aba)</span>
            </a>
            <ThemeToggle />
          </div>
        </div>
      </header>

      <main className={`flex flex-1 flex-col px-4 sm:px-6 ${state.kind === "idle" ? "justify-center py-6 sm:py-10" : "py-6 sm:py-10"}`}>
        {state.kind === "idle" ? (
          <div className="mx-auto w-full max-w-2xl space-y-7 sm:space-y-8">
            <section className="flex flex-col items-center text-center">
              <Tuca
                size={168}
                mood={heroMood}
                lookAt={heroLookAt}
                onHoverChange={setHoveringTuca}
                onPoke={handleHeroPoke}
                className="h-36 w-36 sm:h-44 sm:w-44"
              />
              <div className="relative mt-2">
                <span
                  aria-hidden="true"
                  className="absolute -top-1 left-1/2 size-2.5 -translate-x-1/2 rotate-45 border-l border-t border-border/80 bg-card"
                />
                <p
                  key={speechKey}
                  aria-live="polite"
                  className="tuca-bubble-in relative rounded-full border border-border/80 bg-card px-4 py-1.5 text-xs font-medium text-muted-foreground shadow-xs sm:text-sm"
                >
                  {speechText}
                </p>
              </div>
              <h1 className="mt-5 text-2xl font-bold tracking-tight sm:text-4xl">
                Pergunte ao Orçamento
              </h1>
            </section>

            <section className="space-y-3">
              <QuestionForm
                onSubmit={submit}
                loading={loading}
                onFocusChange={setInputFocused}
                onDraftChange={setDraftLength}
              />
              <p className="text-center text-xs text-muted-foreground">
                Portal da Transparência (CGU)
                {meta ? ` · ${milhoes(meta.registros)} de despesas` : ""}
                {` · ${periodo}`}
              </p>
            </section>

            {meta && meta.exemplos.length > 0 && (
              <section aria-label="Exemplos de perguntas" className="grid grid-cols-1 gap-2 pt-1 sm:grid-cols-2">
                {meta.exemplos.map(({ pergunta }) => (
                  <button
                    key={pergunta}
                    type="button"
                    onClick={() => submit(pergunta)}
                    onPointerEnter={() => setHoveringExample(true)}
                    onPointerLeave={() => setHoveringExample(false)}
                    onFocus={() => setHoveringExample(true)}
                    onBlur={() => setHoveringExample(false)}
                    className="group flex items-center justify-between gap-3 rounded-xl border border-border/65 bg-card/55 px-3.5 py-2.5 text-left text-xs leading-snug text-foreground/90 transition-all hover:border-border hover:bg-card hover:shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:text-[13px]"
                  >
                    <span>{pergunta}</span>
                    <ArrowUpRight className="size-3.5 shrink-0 text-muted-foreground/70 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-foreground" aria-hidden="true" />
                  </button>
                ))}
              </section>
            )}
          </div>
        ) : (
          <div className="mx-auto w-full max-w-3xl">
            <ResultView state={state} onBack={() => setState({ kind: "idle" })} onAsk={submit} loading={loading} />
          </div>
        )}
      </main>

      <footer className="px-4 py-6 sm:px-6">
        <div className="mx-auto flex max-w-5xl flex-col items-center justify-between gap-2 border-t border-border/60 pt-5 text-center text-xs text-muted-foreground sm:flex-row sm:text-left">
          <p>
            Dados abertos da CGU{meta?.baixado_em ? ` (${meta.baixado_em})` : ""} · Projeto independente · Perguntas registradas sem IP
          </p>
          <a href={REPO} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 transition-colors hover:text-foreground">
            <span>GitHub</span>
            <ExternalLink className="size-3" aria-hidden="true" />
            <span className="sr-only">(abre em nova aba)</span>
          </a>
        </div>
      </footer>
    </div>
  );
}

function subscribeTheme(onChange: () => void) {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  return () => observer.disconnect();
}

function getThemeSnapshot() {
  return document.documentElement.dataset.theme === "dark";
}

function ThemeToggle() {
  const dark = useSyncExternalStore(subscribeTheme, getThemeSnapshot, () => null);
  function toggle() {
    const next = dark ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("tema", next);
    } catch {
      // private mode: the choice lasts for this visit only
    }
  }
  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={dark ? "Mudar para o modo claro" : "Mudar para o modo escuro"}
      title={dark ? "Modo claro" : "Modo escuro"}
      className="flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {dark ? <Sun className="size-4" aria-hidden="true" /> : <Moon className="size-4" aria-hidden="true" />}
    </button>
  );
}

function QuestionForm({
  onSubmit,
  loading,
  placeholder = "Ex.: Quanto o Ministério da Saúde pagou em 2024?",
  onFocusChange,
  onDraftChange,
}: {
  onSubmit: (q: string) => void;
  loading: boolean;
  placeholder?: string;
  onFocusChange?: (focused: boolean) => void;
  onDraftChange?: (length: number) => void;
}) {
  const [question, setQuestion] = useState("");
  const canSubmit = !loading && question.trim().length > 0;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(question);
      }}
      className="flex items-center gap-2 rounded-2xl border border-border bg-card p-1.5 pl-4 shadow-[0_6px_28px_rgba(26,25,25,0.06)] transition-all focus-within:border-ring/70 focus-within:ring-2 focus-within:ring-ring/25 dark:shadow-[0_6px_28px_rgba(0,0,0,0.32)]"
    >
      <Search className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      <label htmlFor="question-input" className="sr-only">Pergunta sobre o orçamento e os gastos federais</label>
      <input
        id="question-input"
        value={question}
        onChange={(e) => {
          setQuestion(e.target.value);
          onDraftChange?.(e.target.value.trim().length);
        }}
        onFocus={() => onFocusChange?.(true)}
        onBlur={() => onFocusChange?.(false)}
        maxLength={MAX_CHARS}
        disabled={loading}
        placeholder={placeholder}
        autoComplete="off"
        className="h-10 min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground/75 sm:h-11 sm:text-[15px]"
      />
      {question.length > 0 && (
        <span className="hidden shrink-0 font-mono text-[11px] text-muted-foreground/80 sm:inline">
          {question.length}/{MAX_CHARS}
        </span>
      )}
      <button
        type="submit"
        disabled={!canSubmit}
        aria-label="Perguntar"
        className="flex h-10 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-primary px-4 text-sm font-medium text-primary-foreground transition-all hover:opacity-95 active:scale-[0.98] disabled:opacity-40 sm:h-11"
      >
        {loading ? (
          <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        ) : (
          <ArrowUp className="size-4" aria-hidden="true" />
        )}
        <span className="hidden sm:inline">{loading ? "Buscando" : "Perguntar"}</span>
      </button>
    </form>
  );
}

function LoadingCard({ question }: { question: string }) {
  const [step, setStep] = useState(0);
  const [nudge, setNudge] = useState<string | null>(null);

  useEffect(() => {
    const id = window.setInterval(() => {
      setStep((s) => (s + 1) % LOADING_STEPS.length);
    }, 2400);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    if (!nudge) return;
    const t = window.setTimeout(() => setNudge(null), 1800);
    return () => window.clearTimeout(t);
  }, [nudge]);

  const statusText = nudge ?? LOADING_STEPS[step];

  return (
    <div className="flex flex-col items-center space-y-4 rounded-2xl border border-border bg-card px-6 py-12 text-center shadow-xs">
      <Tuca
        size={128}
        mood="thinking"
        onPoke={() => setNudge("Calma, estou conferindo os números com a lupa!")}
        className="h-28 w-28 sm:h-32 sm:w-32"
      />
      <div className="max-w-lg space-y-1.5">
        <h2 className="text-base font-semibold sm:text-lg">{question}</h2>
        <p key={statusText} className="tuca-bubble-in text-xs text-muted-foreground sm:text-sm">
          {statusText}
        </p>
      </div>
    </div>
  );
}

function ResultView({ state, onBack, onAsk, loading }: { state: Exclude<State, { kind: "idle" }>; onBack: () => void; onAsk: (q: string) => void; loading: boolean }) {
  return (
    <div className="space-y-6">
      <button
        type="button"
        onClick={onBack}
        className="-ml-2 inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-sm text-muted-foreground transition-colors hover:text-foreground"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        <span>Voltar</span>
      </button>

      <section aria-live="polite">
        {state.kind === "loading" && <LoadingCard question={state.question} />}
        {state.kind === "error" && (
          <Notice tone="error" icon={<AlertCircle className="size-4" aria-hidden="true" />} title={state.question}>
            {state.message}
          </Notice>
        )}
        {state.kind === "answer" && <ResultCard key={state.id} question={state.question} answer={state.answer} />}
      </section>

      <section className="pt-2">
        <QuestionForm onSubmit={onAsk} loading={loading} placeholder="Faça outra pergunta sobre o orçamento…" />
      </section>
    </div>
  );
}

function Notice({ tone, icon, title, children, footer }: { tone: "warn" | "error"; icon: React.ReactNode; title: string; children: React.ReactNode; footer?: React.ReactNode }) {
  const colors = tone === "warn" ? "border-amber-500/35 bg-amber-500/5 text-amber-800 dark:text-amber-300" : "border-red-500/35 bg-red-500/5 text-red-800 dark:text-red-300";
  return (
    <div className={`space-y-4 rounded-2xl border p-5 sm:p-6 ${colors}`}>
      <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center">
        <Tuca size={84} mood="confused" className="h-18 w-18 sm:h-22 sm:w-22" />
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            {icon}
            <h2 className="text-sm font-semibold sm:text-base">{title}</h2>
          </div>
          <p className="text-sm leading-relaxed text-foreground">{children}</p>
        </div>
      </div>
      {footer}
    </div>
  );
}

function ResultCard({ question, answer }: { question: string; answer: Answer }) {
  const [view, setView] = useState<"chart" | "table">(answer.chart === "table" ? "table" : "chart");

  if (answer.status === "out_of_scope") {
    return (
      <Notice tone="warn" icon={<HelpCircle className="size-4" aria-hidden="true" />} title="Fora do escopo desta base" footer={<TechnicalTrail answer={answer} />}>
        {answer.text}
      </Notice>
    );
  }
  if (answer.status === "failed") {
    return (
      <Notice tone="error" icon={<AlertCircle className="size-4" aria-hidden="true" />} title="Não foi possível responder" footer={<TechnicalTrail answer={answer} />}>
        {answer.text}
      </Notice>
    );
  }
  if (!answer.answers_question) {
    // the model said its result answers a different question: show the sentence, never the data
    return (
      <Notice tone="warn" icon={<Info className="size-4" aria-hidden="true" />} title="A base não responde exatamente a isso" footer={<TechnicalTrail answer={answer} />}>
        {answer.text}
      </Notice>
    );
  }

  const heroIndex = answer.chart === "number" ? answer.rows[0]?.findIndex((v) => typeof v === "number") ?? -1 : -1;
  const hero = heroIndex >= 0 ? (answer.rows[0][heroIndex] as number) : null;
  const heroIsMoney = heroIndex >= 0 && isMoneyColumn(answer.columns[heroIndex]);
  const canToggle = answer.chart === "bar" || answer.chart === "line";
  const hasData = answer.rows.length > 0 && answer.chart !== "number";

  return (
    <article className="space-y-6 rounded-2xl border border-border bg-card p-5 shadow-xs sm:p-7">
      <div className="space-y-1.5">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1.5">
            <span className="size-1.5 rounded-full bg-emerald-500" aria-hidden="true" />
            Portal da Transparência
          </span>
          {answer.cached && (
            <>
              <span aria-hidden="true">·</span>
              <span>Cache</span>
            </>
          )}
        </div>
        <h2 className="text-xl font-bold tracking-tight sm:text-2xl">{question}</h2>
      </div>

      {hero !== null && (
        <div className="rounded-xl bg-secondary/55 px-5 py-4 sm:px-6 sm:py-5">
          <div className="flex flex-col justify-between gap-1.5 sm:flex-row sm:items-baseline">
            <div className="font-mono text-3xl font-bold tracking-tight sm:text-5xl">
              {heroIsMoney ? compactBRL(hero) : hero.toLocaleString("pt-BR")}
            </div>
            {heroIsMoney && (
              <div className="font-mono text-xs text-muted-foreground">
                {fullBRL(hero)}
              </div>
            )}
          </div>
        </div>
      )}

      <div className="flex flex-col items-start gap-3 sm:flex-row sm:items-center sm:gap-4">
        <Tuca size={80} mood="eureka" className="h-16 w-16 sm:h-20 sm:w-20" />
        <p className="text-base leading-relaxed sm:text-[17px]">{answer.text}</p>
      </div>

      {hasData && (
        <div className="space-y-3 border-t border-border/60 pt-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-medium text-muted-foreground">
              {answer.rows.length} {answer.rows.length === 1 ? "registro" : "registros"}
            </span>
            {canToggle && (
              <div className="flex items-center rounded-lg bg-muted p-0.5" role="group" aria-label="Forma de visualização">
                <ViewButton active={view === "chart"} onClick={() => setView("chart")} icon={<BarChart3 className="size-3.5" aria-hidden="true" />} label="Gráfico" />
                <ViewButton active={view === "table"} onClick={() => setView("table")} icon={<TableIcon className="size-3.5" aria-hidden="true" />} label="Tabela" />
              </div>
            )}
          </div>
          {view === "chart" && answer.chart === "bar" && <BarChart rows={answer.rows} label={answer.text} />}
          {view === "chart" && answer.chart === "line" && <LineChart rows={answer.rows} label={answer.text} />}
          {(view === "table" || !canToggle) && <DataTable answer={answer} caption={`Resultados para "${question}"`} />}
          {answer.truncated && (
            <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Info className="size-3.5" aria-hidden="true" />
              Mostrando as primeiras 1.000 linhas.
            </p>
          )}
        </div>
      )}

      <TechnicalTrail answer={answer} />
    </article>
  );
}

function ViewButton({ active, onClick, icon, label }: { active: boolean; onClick: () => void; icon: React.ReactNode; label: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={`flex h-7 items-center gap-1.5 rounded-md px-2.5 text-xs transition-colors ${active ? "bg-card font-medium text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"}`}
    >
      {icon}
      <span>{label}</span>
    </button>
  );
}

function DataTable({ answer, caption }: { answer: Answer; caption: string }) {
  return (
    <div className="max-h-96 overflow-auto rounded-xl border border-border/70">
      <table className="w-full text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="bg-muted/70">
            {answer.columns.map((c) => (
              <th key={c} scope="col" className="sticky top-0 bg-muted/95 px-3 py-2 text-left text-[11px] font-semibold uppercase tracking-wider text-muted-foreground backdrop-blur-xs">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {answer.rows.map((r, i) => (
            <tr key={i} className="border-t border-border/60 transition-colors hover:bg-muted/35">
              {r.map((v, j) => (
                <td key={j} className={`px-3 py-2 ${typeof v === "number" ? "text-right font-mono text-xs tabular-nums" : ""}`}>
                  {cell(v, answer.columns[j])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TechnicalTrail({ answer }: { answer: Answer }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const tries = answer.attempts === 1 ? "1 tentativa" : `${answer.attempts} tentativas`;
  const cost = answer.cached ? "cache" : `US$ ${answer.cost_usd.toFixed(4)}`;

  async function copy() {
    if (!answer.sql) return;
    try {
      await navigator.clipboard.writeText(answer.sql);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // clipboard blocked: the SQL is still on screen
    }
  }

  return (
    <div className="overflow-hidden rounded-xl border border-border/70 bg-background/60 text-foreground">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-2 px-3.5 py-2.5 text-left text-xs transition-colors hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span className="flex flex-wrap items-center gap-2 text-muted-foreground">
          <Terminal className="size-3.5" aria-hidden="true" />
          <span className="font-medium text-foreground">SQL e custo</span>
          <span aria-hidden="true">·</span>
          <span>{tries}</span>
          <span aria-hidden="true">·</span>
          <span className="font-mono">{cost}</span>
        </span>
        {open ? <ChevronUp className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" /> : <ChevronDown className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />}
      </button>

      {open && (
        <div className="space-y-3 border-t border-border/60 p-3.5 sm:p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
            <span>DuckDB somente leitura · limite {MAX_ATTEMPTS} tentativas · até 1.000 linhas</span>
            {answer.sql && (
              <button
                type="button"
                onClick={copy}
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                aria-label="Copiar a consulta SQL"
              >
                {copied ? <Check className="size-3 text-emerald-600" aria-hidden="true" /> : <Copy className="size-3" aria-hidden="true" />}
                <span>{copied ? "Copiado" : "Copiar SQL"}</span>
              </button>
            )}
          </div>
          <pre className="overflow-x-auto rounded-lg border border-border/70 bg-muted/60 p-3 font-mono text-xs leading-relaxed">
            <code>{answer.sql ?? "Nenhuma consulta foi executada."}</code>
          </pre>
        </div>
      )}
    </div>
  );
}
