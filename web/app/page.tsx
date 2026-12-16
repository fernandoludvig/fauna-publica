"use client";

import { useEffect, useState } from "react";
import {
  AlertCircle, ArrowLeft, ArrowUpRight, BarChart3, Check, CheckCircle2, ChevronDown, ChevronUp, Copy, Cpu,
  Database, DollarSign, ExternalLink, HelpCircle, Info, Loader2, Moon, Search, ShieldCheck, Sparkles, Sun, Table as TableIcon,
  Terminal, TrendingUp, Zap,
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
  teto_diario: "O site atingiu o limite de gasto de hoje com o modelo de IA. Perguntas que alguém já fez hoje continuam respondendo; perguntas novas voltam amanhã.",
  pergunta_invalida: `Escreva uma pergunta de até ${MAX_CHARS} caracteres.`,
};

const POKE_LINES = [
  "Opa! Lupa pronta para investigar o orçamento federal!",
  "Haha, faz cócegas nas penas! Vamos procurar algum gasto?",
  "Dica: me pergunte sobre saúde, educação ou investimentos.",
  "Já li mais de 3 milhões de despesas do Portal da Transparência!",
];

const LOADING_STEPS = [
  "Lendo sua pergunta e ajustando a lupa…",
  "Escrevendo a consulta SQL sobre os dados do Portal da Transparência…",
  "Validando as proteções e conferindo os números no DuckDB…",
  "Organizando a explicação e o gráfico para você…",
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
  let speechNode: React.ReactNode = (
    <>
      Oi! Eu sou o <strong>Tuca</strong>. Me pergunte onde o dinheiro do governo federal foi parar.
    </>
  );

  if (pokeMessage) {
    speechKey = pokeMessage;
    speechNode = pokeMessage;
  } else if (hoveringTuca) {
    speechKey = "hover";
    speechNode = "Opa! Pode clicar em mim ou mandar uma pergunta sobre os gastos públicos!";
  } else if (hoveringExample) {
    speechKey = "example";
    speechNode = "Essa pergunta é ótima! Clique que eu já abro a lupa.";
  } else if (draftLength > 0) {
    speechKey = "typing";
    speechNode = "Boa! Quando terminar, aperte Perguntar que eu busco nos dados.";
  } else if (inputFocused) {
    speechKey = "focus";
    speechNode = "Tô todo ouvidos! Escreva aí o que você quer investigar.";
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
      <header className="sticky top-0 z-40 border-b border-border/80 bg-background/90 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-5xl items-center justify-between px-4 sm:px-6">
          <button type="button" onClick={() => setState({ kind: "idle" })} className="group flex items-center gap-2.5 rounded-lg px-1 py-0.5 text-left hover:opacity-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" aria-label="Ir para a página inicial">
            <Tuca size={38} mood={headerMoodFor(state)} />
            <div className="flex flex-col">
              <span className="text-base font-bold leading-tight tracking-tight">Tuca</span>
              <span className="text-[11px] font-medium leading-none text-muted-foreground">Pergunte sobre o orçamento federal</span>
            </div>
          </button>
          <div className="flex items-center gap-1">
            <a href={REPO} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground">
              <span>Código</span>
              <ExternalLink className="size-3.5" aria-hidden="true" />
              <span className="sr-only">(abre em nova aba)</span>
            </a>
            <ThemeToggle />
          </div>
        </div>
      </header>

      <main className="flex-1 px-4 py-8 sm:px-6 sm:py-12">
        <div className="mx-auto w-full max-w-4xl space-y-8 sm:space-y-10">
          {state.kind === "idle" ? (
            <>
              <section className="space-y-4 pt-2 text-center sm:pt-4">
                <div className="flex flex-col items-center gap-3">
                  <Tuca
                    size={160}
                    mood={heroMood}
                    lookAt={heroLookAt}
                    onHoverChange={setHoveringTuca}
                    onPoke={handleHeroPoke}
                    className="h-36 w-36 sm:h-44 sm:w-44"
                  />
                  <div className="relative max-w-md">
                    <span
                      aria-hidden="true"
                      className="absolute -top-1.5 left-1/2 size-3 -translate-x-1/2 rotate-45 border-l border-t border-border bg-card"
                    />
                    <p
                      key={speechKey}
                      aria-live="polite"
                      className="tuca-bubble-in relative rounded-2xl border border-border bg-card px-4 py-2 text-sm shadow-sm"
                    >
                      {speechNode}
                    </p>
                  </div>
                </div>
                <div className="inline-flex items-center gap-2 rounded-full border border-border/80 bg-secondary/80 px-3.5 py-1 text-xs font-medium">
                  <Sparkles className="size-3.5" aria-hidden="true" />
                  <span>Agente text-to-SQL sobre {meta ? milhoes(meta.registros) : "milhões"} de despesas federais</span>
                </div>
                <h1 className="mx-auto max-w-2xl text-3xl font-extrabold leading-[1.15] tracking-tight sm:text-5xl">
                  Pergunte em português, o Tuca investiga os gastos públicos
                </h1>
                <p className="mx-auto max-w-xl text-sm leading-relaxed text-muted-foreground sm:text-base">
                  Receba o número, uma frase explicando, o gráfico e a trilha técnica: o SQL que rodou, quantas tentativas levou e quanto custou. Tudo a partir dos dados abertos do Portal da Transparência.
                </p>
              </section>

              <section className="space-y-3 rounded-2xl border border-border bg-card/90 p-4 shadow-md sm:p-6">
                <div className="flex items-center justify-between px-1">
                  <label htmlFor="question-input" className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    <Cpu className="size-3.5" aria-hidden="true" />
                    <span>Sua pergunta sobre o orçamento federal</span>
                  </label>
                  <span className="hidden text-[11px] text-muted-foreground sm:inline">Dados de {periodo}</span>
                </div>
                <QuestionForm
                  onSubmit={submit}
                  loading={loading}
                  onFocusChange={setInputFocused}
                  onDraftChange={setDraftLength}
                />
              </section>

              {meta && (
                <section className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Exemplos prontos para testar</h2>
                    <span className="text-[11px] text-muted-foreground">Clique para perguntar</span>
                  </div>
                  <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                    {meta.exemplos.map(({ categoria, pergunta }) => (
                      <button
                        key={pergunta}
                        type="button"
                        onClick={() => submit(pergunta)}
                        onPointerEnter={() => setHoveringExample(true)}
                        onPointerLeave={() => setHoveringExample(false)}
                        onFocus={() => setHoveringExample(true)}
                        onBlur={() => setHoveringExample(false)}
                        className="group flex items-start justify-between gap-3 rounded-xl border border-border/80 bg-card/80 p-3.5 text-left transition-all hover:border-primary/50 hover:shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        <div className="space-y-1 pr-2">
                          <span className="inline-block rounded-md bg-secondary px-1.5 text-[10px] leading-4 text-muted-foreground">{categoria}</span>
                          <p className="text-xs font-medium leading-snug sm:text-sm">{pergunta}</p>
                        </div>
                        <ArrowUpRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" aria-hidden="true" />
                      </button>
                    ))}
                  </div>
                </section>
              )}

              <section className="grid grid-cols-1 gap-3.5 pt-2 sm:grid-cols-3">
                <Feature icon={<Database className="size-4" aria-hidden="true" />} title="DuckDB">
                  {meta ? `${meta.registros.toLocaleString("pt-BR")} registros` : "Milhões de registros"} de execução da despesa (empenhado, liquidado e pago), de {periodo}.
                </Feature>
                <Feature icon={<ShieldCheck className="size-4" aria-hidden="true" />} title="SQL gate">
                  O SQL do modelo é validado em código: só um SELECT de leitura, sem acesso a arquivos ou rede, até 1.000 linhas.
                </Feature>
                <Feature icon={<TrendingUp className="size-4" aria-hidden="true" />} title="Trilha transparente">
                  Cada resposta mostra a consulta exata, o número de tentativas e o custo em dólares.
                </Feature>
              </section>
            </>
          ) : (
            <ResultView state={state} onBack={() => setState({ kind: "idle" })} onAsk={submit} loading={loading} />
          )}
        </div>
      </main>

      <footer className="border-t border-border/80 bg-muted/40 px-4 py-8 sm:px-6">
        <div className="mx-auto flex max-w-5xl flex-col items-center justify-between gap-4 text-xs text-muted-foreground sm:flex-row">
          <div className="space-y-1 text-center sm:text-left">
            <p>Dados abertos do Portal da Transparência (CGU), baixados em {meta?.baixado_em ?? "—"}. Projeto independente, sem vínculo oficial.</p>
            <p>As perguntas digitadas aqui são registradas, sem o seu IP, para acompanhar a qualidade e o custo das respostas.</p>
          </div>
          <a href={REPO} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 hover:text-foreground">
            <span>Repositório</span>
            <ExternalLink className="size-3" aria-hidden="true" />
            <span className="sr-only">(abre em nova aba)</span>
          </a>
        </div>
      </footer>
    </div>
  );
}

function ThemeToggle() {
  const [dark, setDark] = useState<boolean | null>(null);
  useEffect(() => setDark(document.documentElement.dataset.theme === "dark"), []);
  function toggle() {
    const next = dark ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("tema", next);
    } catch {
      // private mode: the choice lasts for this visit only
    }
    setDark(!dark);
  }
  return (
    <button type="button" onClick={toggle} aria-label={dark ? "Mudar para o modo claro" : "Mudar para o modo escuro"} title={dark ? "Modo claro" : "Modo escuro"} className="flex size-9 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
      {dark ? <Sun className="size-4" aria-hidden="true" /> : <Moon className="size-4" aria-hidden="true" />}
    </button>
  );
}

function Feature({ icon, title, children }: { icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5 rounded-xl border border-border/70 bg-card/60 p-4">
      <div className="flex items-center gap-2">
        {icon}
        <h3 className="text-xs font-semibold uppercase tracking-wider">{title}</h3>
      </div>
      <p className="text-xs leading-relaxed text-muted-foreground">{children}</p>
    </div>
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
  return (
    <form
      className="flex flex-col items-stretch gap-2.5 sm:flex-row"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(question);
      }}
    >
      <div className="relative flex-1">
        <label htmlFor="question-input" className="sr-only">Pergunta sobre o orçamento e os gastos federais</label>
        <Search className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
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
          className="h-12 w-full rounded-xl border border-border bg-card pl-10 pr-16 text-sm shadow-sm outline-none focus-visible:ring-2 focus-visible:ring-ring sm:text-base"
        />
        <span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 font-mono text-[11px] text-muted-foreground">
          {question.length}/{MAX_CHARS}
        </span>
      </div>
      <button type="submit" disabled={loading || !question.trim()} className="flex h-12 items-center justify-center gap-2 rounded-xl bg-primary px-6 font-medium text-primary-foreground shadow-sm transition-all active:scale-[0.99] disabled:opacity-50">
        {loading ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <Sparkles className="size-4" aria-hidden="true" />}
        <span>{loading ? "Calculando…" : "Perguntar"}</span>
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
    <div className="flex flex-col items-center space-y-4 rounded-2xl border border-border bg-card px-6 py-10 text-center shadow-sm sm:p-12">
      <Tuca
        size={128}
        mood="thinking"
        onPoke={() => setNudge("Calma, estou conferindo cada centavo com a lupa!")}
        className="h-28 w-28 sm:h-32 sm:w-32"
      />
      <div className="space-y-1.5">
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
      <button type="button" onClick={onBack} className="-ml-2 flex items-center gap-1.5 rounded-lg px-2 py-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden="true" />
        <span>Voltar ao início</span>
      </button>

      <section aria-live="polite">
        {state.kind === "loading" && <LoadingCard question={state.question} />}
        {state.kind === "error" && (
          <Notice tone="error" icon={<AlertCircle className="size-5" aria-hidden="true" />} title={state.question}>
            {state.message}
          </Notice>
        )}
        {state.kind === "answer" && <ResultCard key={state.id} question={state.question} answer={state.answer} />}
      </section>

      <section className="space-y-3 rounded-xl border border-border/80 bg-muted/40 p-4 sm:p-5">
        <div className="flex items-center gap-2">
          <Sparkles className="size-4" aria-hidden="true" />
          <h2 className="text-sm font-semibold">Faça outra pergunta sobre o orçamento</h2>
        </div>
        <QuestionForm onSubmit={onAsk} loading={loading} placeholder="Ex.: Quanto o governo federal pagou em investimentos em 2024?" />
      </section>
    </div>
  );
}

function Notice({ tone, icon, title, children, footer }: { tone: "warn" | "error"; icon: React.ReactNode; title: string; children: React.ReactNode; footer?: React.ReactNode }) {
  const colors = tone === "warn" ? "border-amber-500/40 bg-amber-500/5 text-amber-700 dark:text-amber-400" : "border-red-500/40 bg-red-500/5 text-red-700 dark:text-red-400";
  return (
    <div className={`space-y-4 rounded-2xl border p-5 shadow-sm sm:p-6 ${colors}`}>
      <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center">
        <Tuca size={84} mood="confused" className="h-18 w-18 sm:h-22 sm:w-22" />
        <div className="space-y-1.5">
          <div className="flex items-center gap-2">
            {icon}
            <h2 className="text-base font-semibold">{title}</h2>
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
      <Notice tone="warn" icon={<HelpCircle className="size-5" aria-hidden="true" />} title="Pergunta fora do que esta base cobre" footer={<TechnicalTrail answer={answer} />}>
        {answer.text}
      </Notice>
    );
  }
  if (answer.status === "failed") {
    return (
      <Notice tone="error" icon={<AlertCircle className="size-5" aria-hidden="true" />} title="Não foi possível responder a esta pergunta" footer={<TechnicalTrail answer={answer} />}>
        {answer.text}
      </Notice>
    );
  }
  if (!answer.answers_question) {
    // the model said its result answers a different question: show the sentence, never the data
    return (
      <Notice tone="warn" icon={<Info className="size-5" aria-hidden="true" />} title="A base não responde exatamente a isso" footer={<TechnicalTrail answer={answer} />}>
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
    <div className="overflow-hidden rounded-2xl border border-border bg-card/95 shadow-md">
      <div className="h-1.5 w-full bg-gradient-to-r from-[#f1bd45] via-[#e8820f] to-[#c25e0c]" />
      <div className="space-y-6 p-5 sm:p-6">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-md bg-secondary px-2 py-0.5 text-xs font-medium">
              <CheckCircle2 className="size-3.5 text-emerald-500" aria-hidden="true" />
              Consulta concluída
            </span>
            {answer.cached && <span className="rounded-md border border-border px-2 py-0.5 text-xs text-muted-foreground">Resposta em cache</span>}
            <span className="text-xs text-muted-foreground">Portal da Transparência (CGU)</span>
          </div>
          <h2 className="pt-1 text-xl font-bold tracking-tight sm:text-2xl">{question}</h2>
        </div>

        {hero !== null && (
          <div className="rounded-xl border border-primary/20 bg-primary/5 p-5 sm:p-6">
            <div className="flex flex-col justify-between gap-2 sm:flex-row sm:items-baseline">
              <div>
                <span className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Valor encontrado</span>
                <div className="mt-1 font-mono text-4xl font-extrabold tracking-tight sm:text-5xl">{heroIsMoney ? compactBRL(hero) : hero.toLocaleString("pt-BR")}</div>
              </div>
              {heroIsMoney && (
                <div className="self-start rounded-md border border-border/80 bg-background/80 px-2.5 py-1.5 font-mono text-xs text-muted-foreground sm:self-auto">
                  Valor exato: {fullBRL(hero)}
                </div>
              )}
            </div>
          </div>
        )}

        <div className="flex flex-col items-start gap-3 sm:flex-row sm:items-center sm:gap-4">
          <Tuca size={80} mood="eureka" className="h-16 w-16 sm:h-20 sm:w-20" />
          <div className="space-y-1">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              O Tuca explica
            </h3>
            <p className="text-base leading-relaxed sm:text-lg">{answer.text}</p>
          </div>
        </div>

        {hasData && (
          <div className="space-y-3 pt-2">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/70 pb-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Evidência numérica ({answer.rows.length} {answer.rows.length === 1 ? "registro" : "registros"})
              </span>
              {canToggle && (
                <div className="flex items-center rounded-lg border border-border bg-muted p-0.5" role="group" aria-label="Forma de visualização">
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
                Mostrando as primeiras 1.000 linhas, o limite de segurança da consulta.
              </p>
            )}
          </div>
        )}

        <TechnicalTrail answer={answer} />
      </div>
    </div>
  );
}

function ViewButton({ active, onClick, icon, label }: { active: boolean; onClick: () => void; icon: React.ReactNode; label: string }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={active} className={`flex h-7 items-center gap-1.5 rounded-md px-2.5 text-xs ${active ? "bg-card font-medium shadow-sm" : "text-muted-foreground hover:text-foreground"}`}>
      {icon}
      <span>{label}</span>
    </button>
  );
}

function DataTable({ answer, caption }: { answer: Answer; caption: string }) {
  return (
    <div className="max-h-96 overflow-auto rounded-lg border border-border/80">
      <table className="w-full text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="bg-muted">
            {answer.columns.map((c) => (
              <th key={c} scope="col" className="sticky top-0 bg-muted px-3 py-2 text-left text-xs font-semibold uppercase tracking-wider text-muted-foreground">{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {answer.rows.map((r, i) => (
            <tr key={i} className="border-t border-border/70">
              {r.map((v, j) => (
                <td key={j} className={`px-3 py-2 ${typeof v === "number" ? "text-right font-mono tabular-nums" : ""}`}>{cell(v, answer.columns[j])}</td>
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
  const cost = answer.cached ? "Cache (US$ 0,00)" : `US$ ${answer.cost_usd.toFixed(4)}`;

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
    <div className="overflow-hidden rounded-xl border border-border/80 bg-card/60 text-foreground shadow-sm">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-center justify-between p-4 text-left hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex size-8 items-center justify-center rounded-lg bg-secondary">
            <Terminal className="size-4" aria-hidden="true" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-semibold tracking-tight">Trilha técnica &amp; SQL</span>
              <span className="rounded-md border border-border px-1.5 text-xs">{tries}</span>
              <span className="rounded-md bg-secondary px-1.5 font-mono text-xs">{cost}</span>
            </div>
            <p className="mt-0.5 text-xs text-muted-foreground">A consulta que rodou, as proteções e o custo</p>
          </div>
        </div>
        <div className="flex items-center gap-2 text-muted-foreground">
          <span className="hidden text-xs font-medium sm:inline">{open ? "Recolher" : "Ver detalhes"}</span>
          {open ? <ChevronUp className="size-4" aria-hidden="true" /> : <ChevronDown className="size-4" aria-hidden="true" />}
        </div>
      </button>

      {open && (
        <div className="space-y-4 border-t border-border/70 bg-muted/40 p-4 sm:p-5">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Stat icon={<Zap className="size-3.5 text-amber-500" aria-hidden="true" />} label="Tentativas de SQL">{tries} (limite: {MAX_ATTEMPTS})</Stat>
            <Stat icon={<DollarSign className="size-3.5 text-emerald-500" aria-hidden="true" />} label="Custo">{answer.cached ? "US$ 0,0000 (cache)" : `US$ ${answer.cost_usd.toFixed(5)}`}</Stat>
            <Stat icon={<ShieldCheck className="size-3.5 text-blue-500" aria-hidden="true" />} label="SQL gate">Só leitura, até 1.000 linhas</Stat>
          </div>
          <div>
            <div className="mb-2 flex items-center justify-between">
              <span className="flex items-center gap-1.5 text-xs font-semibold">
                <Terminal className="size-3.5 text-muted-foreground" aria-hidden="true" />
                Consulta executada no DuckDB
              </span>
              {answer.sql && (
                <button type="button" onClick={copy} className="flex h-7 items-center gap-1.5 rounded-md px-2 text-xs text-muted-foreground hover:text-foreground" aria-label="Copiar a consulta SQL">
                  {copied ? <Check className="size-3 text-emerald-600" aria-hidden="true" /> : <Copy className="size-3" aria-hidden="true" />}
                  <span>{copied ? "Copiado" : "Copiar SQL"}</span>
                </button>
              )}
            </div>
            <pre className="overflow-x-auto rounded-lg border border-border/80 bg-muted p-3.5 font-mono text-xs leading-relaxed">
              <code>{answer.sql ?? "Nenhuma consulta foi executada: a pergunta foi recusada antes de gerar SQL."}</code>
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}

function Stat({ icon, label, children }: { icon: React.ReactNode; label: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-border/60 bg-background/80 p-3">
      <div className="mb-1 flex items-center gap-1.5 text-xs text-muted-foreground">
        {icon}
        <span>{label}</span>
      </div>
      <p className="text-sm font-semibold">{children}</p>
    </div>
  );
}
