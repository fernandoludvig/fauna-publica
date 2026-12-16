"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import {
  AlertCircle, ArrowLeft, ArrowUp, ArrowUpRight, BarChart3, Check, ChevronDown, ChevronUp, Copy,
  ExternalLink, HelpCircle, Info, Loader2, Moon, Search, Sparkles, Sun, Table as TableIcon, Terminal,
} from "lucide-react";
import { BarChart, LineChart } from "./Chart";
import { Onca, preloadOncaAssets } from "./Onca";
import { Tuca, preloadTucaAssets, type TucaMood } from "./Tuca";
import { cell, detectUnit, formatCompact, formatFull } from "@/lib/format";

const API =
  process.env.NEXT_PUBLIC_API_URL ??
  (process.env.NODE_ENV === "production" ? "https://pergunte-ao-orcamento-api.onrender.com" : "http://localhost:8000");
const REPO = "https://github.com/fernandoludvig/pergunte-ao-orcamento";
const MAX_CHARS = 300;
const MAX_ATTEMPTS = 3;

type AgentKey = "tuca" | "onca";
type SelectedAgent = "auto" | AgentKey;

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
  agente?: AgentKey | "fora";
};

type AgentMeta = {
  nome: string;
  periodo: { inicio?: string; fim?: string; atualizado_em?: string };
  registros: number;
  exemplos: { categoria: string; pergunta: string }[];
};

type Meta = {
  baixado_em: string;
  periodo: { inicio: string; fim: string };
  registros: number;
  exemplos: { categoria: string; pergunta: string }[];
  agentes?: Partial<Record<AgentKey, AgentMeta>>;
};

type State =
  | { kind: "idle" }
  | { kind: "loading"; question: string; requested: SelectedAgent }
  | { kind: "answer"; question: string; answer: Answer; id: number }
  | { kind: "error"; question: string; message: string; requested: SelectedAgent };

const ERRORS: Record<string, string> = {
  limite_diario_visitante: "Você chegou ao limite de perguntas de hoje. Volte amanhã.",
  teto_diario: "O site atingiu o limite diário de uso da IA. Perguntas já respondidas hoje continuam funcionando; novas voltam amanhã.",
  pergunta_invalida: `Escreva uma pergunta de até ${MAX_CHARS} caracteres.`,
};

const TUCA_POKE_LINES = [
  "Lupa pronta! O que vamos investigar no orçamento?",
  "Haha, faz cócegas nas penas!",
  "Me pergunte sobre saúde, educação ou emendas.",
  "Consulto milhões de registros do Portal da Transparência.",
];

const ONCA_POKE_LINES = [
  "Capacete firme! Vamos checar as obras federais?",
  "Haha, cuidado com as manchinhas!",
  "Me pergunte sobre obras paradas, motivos e execução física.",
  "Acompanho os dados do Obrasgov e pagamentos da CGU.",
];

const LOADING_STEPS: Record<SelectedAgent, string[]> = {
  auto: [
    "Encaminhando sua pergunta para o morador certo…",
    "Gerando e validando a consulta SQL…",
    "Conferindo os números na base…",
    "Organizando a resposta…",
  ],
  tuca: [
    "Lendo sua pergunta e ajustando a lupa…",
    "Gerando a consulta SQL no orçamento federal…",
    "Validando e conferindo os números…",
    "Organizando a resposta…",
  ],
  onca: [
    "Abrindo os registros de obras federais…",
    "Gerando a consulta SQL no Obrasgov…",
    "Conferindo situação, paralisações e cobertura…",
    "Organizando a resposta…",
  ],
};

const mes = (v: string) => v.replace("-", "/");
const milhoes = (n: number) => `${(n / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} milhões`;
const milhares = (n: number) => n.toLocaleString("pt-BR");

function headerMoodFor(state: State): TucaMood {
  if (state.kind === "loading") return "thinking";
  if (state.kind === "error") return "confused";
  if (state.kind === "answer") {
    if (state.answer.status !== "ok" || !state.answer.answers_question) return "confused";
    return "eureka";
  }
  return "idle";
}

function extractCoverageNote(answer: Answer): string | null {
  const cols = answer.columns.map((c) => c.toLowerCase());
  const withPayIdx = cols.findIndex((c) => c.includes("obras_com_pagamento") || c.includes("com_pagamento"));
  const totalIdx = cols.findIndex((c) => c === "total_obras" || c === "obras_total" || c.includes("obras_do_grupo"));
  if (withPayIdx >= 0 && totalIdx >= 0 && answer.rows.length > 0) {
    const withPay = answer.rows.reduce((acc, r) => acc + (typeof r[withPayIdx] === "number" ? Number(r[withPayIdx]) : 0), 0);
    const total = answer.rows.reduce((acc, r) => acc + (typeof r[totalIdx] === "number" ? Number(r[totalIdx]) : 0), 0);
    if (total > 0) {
      return `Cobertura dos pagamentos: encontrados para ${withPay.toLocaleString("pt-BR")} de ${total.toLocaleString("pt-BR")} obras (pagamentos CGU de jan/2023 em diante).`;
    }
  }
  const match = answer.text.match(/[^.]*pagamentos? encontrados? para[^.]*\./i);
  if (match) return match[0].trim();
  return null;
}

export default function Home() {
  const [state, setState] = useState<State>({ kind: "idle" });
  const [meta, setMeta] = useState<Meta | null>(null);
  const [selected, setSelected] = useState<SelectedAgent>("auto");
  const [showExamples, setShowExamples] = useState(false);

  const [inputFocused, setInputFocused] = useState(false);
  const [draftLength, setDraftLength] = useState(0);
  const [hoveringMascot, setHoveringMascot] = useState<AgentKey | null>(null);
  const [pokeMessage, setPokeMessage] = useState<string | null>(null);

  useEffect(() => {
    fetch(`${API}/api/meta`).then((r) => r.json()).then(setMeta).catch(() => setMeta(null));
    preloadTucaAssets();
    preloadOncaAssets();
  }, []);

  useEffect(() => {
    if (!pokeMessage) return;
    const t = window.setTimeout(() => setPokeMessage(null), 2600);
    return () => window.clearTimeout(t);
  }, [pokeMessage]);

  function goHome() {
    setState({ kind: "idle" });
    setSelected("auto");
    setDraftLength(0);
    setInputFocused(false);
    setHoveringMascot(null);
    setPokeMessage(null);
  }

  function openAgentChat(who: AgentKey) {
    setState({ kind: "idle" });
    setSelected(who);
    setHoveringMascot(null);
    setPokeMessage(null);
    window.requestAnimationFrame(() => {
      document.getElementById("question-input")?.focus();
    });
  }

  async function submit(q: string, overrideAgent?: SelectedAgent) {
    const question = q.trim();
    if (!question) return;
    const target = overrideAgent ?? selected;
    setInputFocused(false);
    setDraftLength(0);
    setPokeMessage(null);
    setShowExamples(false);
    setState({ kind: "loading", question, requested: target });
    window.scrollTo({ top: 0 });
    try {
      const payload: { question: string; agente?: AgentKey } = { question };
      if (target !== "auto") payload.agente = target;
      const r = await fetch(`${API}/api/ask`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(payload),
      });
      const body = await r.json();
      if (!r.ok) {
        setState({ kind: "error", question, message: ERRORS[body.error] ?? "Algo deu errado. Tente de novo.", requested: target });
        return;
      }
      setState({ kind: "answer", question, answer: body, id: Date.now() });
    } catch {
      setState({
        kind: "error",
        question,
        message: "Não consegui falar com o servidor. Tente de novo em instantes.",
        requested: target,
      });
    }
  }

  const loading = state.kind === "loading";
  const tucaMeta = meta?.agentes?.tuca;
  const oncaMeta = meta?.agentes?.onca;
  const periodoTuca = meta ? `${mes(meta.periodo.inicio)} a ${mes(meta.periodo.fim)}` : "2023 em diante";

  const isAttentive = inputFocused || draftLength > 0;
  const heroMood: TucaMood = isAttentive ? "curious" : "idle";
  const heroLookAt = isAttentive ? "down" : "default";

  let speechKey = `${selected}-default`;
  let speechText =
    selected === "tuca"
      ? "Oi! Pergunte onde o dinheiro do orçamento federal foi parar."
      : selected === "onca"
        ? "Oi! Eu sou a Pinta. Pergunte sobre obras públicas federais e obras paradas."
        : "Clique no Tuca ou na Pinta — ou pergunte aqui direto.";

  if (pokeMessage) {
    speechKey = pokeMessage;
    speechText = pokeMessage;
  } else if (hoveringMascot === "tuca") {
    speechKey = `hover-tuca-${selected}`;
    speechText =
      selected === "auto"
        ? "Clique em mim para abrir o chat sobre gastos federais!"
        : "Tuca na escuta! Pergunte sobre despesas do orçamento federal.";
  } else if (hoveringMascot === "onca") {
    speechKey = `hover-onca-${selected}`;
    speechText =
      selected === "auto"
        ? "Clique em mim para abrir o chat sobre obras paralisadas!"
        : "Pinta na área! Pergunte sobre obras federais e paralisações.";
  } else if (draftLength > 0) {
    speechKey = "typing";
    speechText = "Aperte Enter que a gente busca nos dados.";
  } else if (inputFocused) {
    speechKey = "focus";
    speechText =
      selected === "onca"
        ? "Tô ouvindo — qual obra ou estado você quer investigar?"
        : "Tô ouvindo — o que você quer investigar?";
  }

  function handlePoke(who: AgentKey, count: number, mood: TucaMood) {
    if (mood === "confused") {
      setPokeMessage(who === "onca" ? "Ei, calma aí que o capacete gira! 😅" : "Ei, calma aí que eu fico tonto! 😅");
      return;
    }
    const lines = who === "onca" ? ONCA_POKE_LINES : TUCA_POKE_LINES;
    setPokeMessage(lines[(count - 1) % lines.length]);
  }

  const examplesForTab =
    selected === "onca"
      ? oncaMeta?.exemplos ?? []
      : selected === "tuca"
        ? tucaMeta?.exemplos ?? meta?.exemplos ?? []
        : [
            ...(tucaMeta?.exemplos?.slice(0, 2) ?? meta?.exemplos?.slice(0, 2) ?? []),
            ...(oncaMeta?.exemplos?.slice(0, 2) ?? []),
          ];

  const placeholder =
    selected === "onca"
      ? "Ex.: Quantas obras estão paralisadas no Maranhão?"
      : selected === "tuca"
        ? "Ex.: Quanto o Ministério da Saúde pagou em 2024?"
        : "Ex.: Quanto a Saúde pagou em 2024? Ou: obras paradas no MA?";

  const provenanceText =
    selected === "onca"
      ? `Obrasgov${oncaMeta?.registros ? ` · ${milhares(oncaMeta.registros)} obras` : ""}${oncaMeta?.periodo?.atualizado_em ? ` · atualizado em ${oncaMeta.periodo.atualizado_em}` : ""}`
      : selected === "tuca"
        ? `Portal da Transparência (CGU)${meta ? ` · ${milhoes(meta.registros)} de despesas` : ""} · ${periodoTuca}`
        : `CGU (${periodoTuca}) · Obrasgov${oncaMeta?.registros ? ` (${milhares(oncaMeta.registros)} obras)` : ""}`;

  const activeHeaderMood = headerMoodFor(state);

  return (
    <div className="flex min-h-dvh flex-col bg-background text-foreground">
      <header className="sticky top-0 z-40 bg-background/85 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-5xl items-center justify-between px-4 sm:h-16 sm:px-6">
          <button
            type="button"
            onClick={goHome}
            className="flex items-center gap-2.5 rounded-full py-1 pr-2 text-left transition-opacity hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            aria-label="Ir para a página inicial da Fauna Pública"
          >
            <span className="flex items-center -space-x-2">
              <Tuca size={32} mood={activeHeaderMood} className="ring-2 ring-background" />
              <Onca size={32} mood={activeHeaderMood} className="ring-2 ring-background" />
            </span>
            <span className="text-[15px] font-bold tracking-tight">Fauna Pública</span>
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
          <div className="mx-auto w-full max-w-2xl space-y-6 sm:space-y-7">
            <section className="flex flex-col items-center text-center">
              {selected === "auto" ? (
                <div className="flex items-end justify-center gap-1 sm:gap-3">
                  <Tuca
                    size={152}
                    mood={heroMood}
                    lookAt={heroLookAt}
                    onHoverChange={(h) => setHoveringMascot(h ? "tuca" : null)}
                    onPoke={() => openAgentChat("tuca")}
                    className="h-32 w-32 sm:h-40 sm:w-40"
                  />
                  <Onca
                    size={152}
                    mood={heroMood}
                    lookAt={heroLookAt}
                    onHoverChange={(h) => setHoveringMascot(h ? "onca" : null)}
                    onPoke={() => openAgentChat("onca")}
                    className="h-32 w-32 sm:h-40 sm:w-40"
                  />
                </div>
              ) : selected === "tuca" ? (
                <Tuca
                  size={168}
                  mood={heroMood}
                  lookAt={heroLookAt}
                  onHoverChange={(h) => setHoveringMascot(h ? "tuca" : null)}
                  onPoke={(c, m) => handlePoke("tuca", c, m)}
                  className="h-36 w-36 sm:h-44 sm:w-44"
                />
              ) : (
                <Onca
                  size={168}
                  mood={heroMood}
                  lookAt={heroLookAt}
                  onHoverChange={(h) => setHoveringMascot(h ? "onca" : null)}
                  onPoke={(c, m) => handlePoke("onca", c, m)}
                  className="h-36 w-36 sm:h-44 sm:w-44"
                />
              )}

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

              <h1 className="mt-4 text-2xl font-bold tracking-tight sm:text-4xl">
                {selected === "tuca"
                  ? "Pergunte ao Orçamento"
                  : selected === "onca"
                    ? "Investigue Obras Federais"
                    : "Fauna Pública"}
              </h1>
            </section>

            <section className="space-y-3">
              <div className="flex justify-center">
                <AgentTabs selected={selected} onChange={(next) => { setSelected(next); setPokeMessage(null); }} />
              </div>

              <QuestionForm
                onSubmit={(q) => submit(q)}
                loading={loading}
                placeholder={placeholder}
                onFocusChange={setInputFocused}
                onDraftChange={setDraftLength}
              />

              <div className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                <span>{provenanceText}</span>
                {examplesForTab.length > 0 && (
                  <>
                    <span aria-hidden="true">·</span>
                    <button
                      type="button"
                      onClick={() => setShowExamples((v) => !v)}
                      aria-expanded={showExamples}
                      className="inline-flex items-center gap-1 font-medium text-foreground/80 underline-offset-4 transition-colors hover:text-foreground hover:underline"
                    >
                      <span>{showExamples ? "Ocultar exemplos" : "Ver exemplos"}</span>
                    </button>
                  </>
                )}
              </div>

              {showExamples && examplesForTab.length > 0 && (
                <div className="tuca-bubble-in grid grid-cols-1 gap-2 pt-2 sm:grid-cols-2">
                  {examplesForTab.slice(0, 4).map(({ pergunta }) => (
                    <button
                      key={pergunta}
                      type="button"
                      onClick={() => submit(pergunta)}
                      className="group flex items-center justify-between gap-2 rounded-xl border border-border/65 bg-card/60 px-3.5 py-2.5 text-left text-xs leading-snug text-foreground/90 transition-all hover:border-border hover:bg-card hover:shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <span>{pergunta}</span>
                      <ArrowUpRight className="size-3.5 shrink-0 text-muted-foreground/70 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-foreground" aria-hidden="true" />
                    </button>
                  ))}
                </div>
              )}
            </section>
          </div>
        ) : (
          <div className="mx-auto w-full max-w-3xl">
            <ResultView
              state={state}
              selected={selected}
              onSelectAgent={setSelected}
              onBack={goHome}
              onAsk={(q) => submit(q)}
              loading={loading}
            />
          </div>
        )}
      </main>

      <footer className="px-4 py-6 sm:px-6">
        <div className="mx-auto flex max-w-5xl flex-col items-center justify-between gap-2 border-t border-border/60 pt-5 text-center text-xs text-muted-foreground sm:flex-row sm:text-left">
          <p>
            Fauna Pública · Dados abertos da CGU{meta?.baixado_em ? ` (${meta.baixado_em})` : ""} e Obrasgov · Projeto independente · Perguntas registradas sem IP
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

function AgentTabs({ selected, onChange }: { selected: SelectedAgent; onChange: (v: SelectedAgent) => void }) {
  const base =
    "inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";
  const active = "bg-card text-foreground shadow-xs ring-1 ring-border/80";
  const idle = "text-muted-foreground hover:text-foreground";

  return (
    <div role="tablist" aria-label="Escolher agente da Fauna Pública" className="inline-flex items-center gap-1 rounded-full bg-secondary/80 p-1">
      <button type="button" role="tab" aria-selected={selected === "auto"} onClick={() => onChange("auto")} className={`${base} ${selected === "auto" ? active : idle}`}>
        <Sparkles className="size-3" aria-hidden="true" />
        <span>Automático</span>
      </button>
      <button type="button" role="tab" aria-selected={selected === "tuca"} onClick={() => onChange("tuca")} className={`${base} ${selected === "tuca" ? active : idle}`}>
        <Tuca size={18} />
        <span>Tuca · Orçamento</span>
      </button>
      <button type="button" role="tab" aria-selected={selected === "onca"} onClick={() => onChange("onca")} className={`${base} ${selected === "onca" ? active : idle}`}>
        <Onca size={18} />
        <span>Pinta · Obras</span>
      </button>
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
      <label htmlFor="question-input" className="sr-only">Pergunta para a Fauna Pública</label>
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

function LoadingCard({ question, requested }: { question: string; requested: SelectedAgent }) {
  const [step, setStep] = useState(0);
  const [nudge, setNudge] = useState<string | null>(null);
  const steps = LOADING_STEPS[requested];

  useEffect(() => {
    const id = window.setInterval(() => {
      setStep((s) => (s + 1) % steps.length);
    }, 2400);
    return () => window.clearInterval(id);
  }, [steps.length]);

  useEffect(() => {
    if (!nudge) return;
    const t = window.setTimeout(() => setNudge(null), 1800);
    return () => window.clearTimeout(t);
  }, [nudge]);

  const statusText = nudge ?? steps[step];

  return (
    <div className="flex flex-col items-center space-y-4 rounded-2xl border border-border bg-card px-6 py-12 text-center shadow-xs">
      {requested === "onca" ? (
        <Onca
          size={128}
          mood="thinking"
          onPoke={() => setNudge("Calma, estou conferindo as obras com a lupa!")}
          className="h-28 w-28 sm:h-32 sm:w-32"
        />
      ) : requested === "tuca" ? (
        <Tuca
          size={128}
          mood="thinking"
          onPoke={() => setNudge("Calma, estou conferindo os números com a lupa!")}
          className="h-28 w-28 sm:h-32 sm:w-32"
        />
      ) : (
        <div className="flex items-end justify-center gap-2">
          <Tuca size={108} mood="thinking" onPoke={() => setNudge("A gente já está conferindo!")} className="h-24 w-24 sm:h-28 sm:w-28" />
          <Onca size={108} mood="thinking" onPoke={() => setNudge("A gente já está conferindo!")} className="h-24 w-24 sm:h-28 sm:w-28" />
        </div>
      )}
      <div className="max-w-lg space-y-1.5">
        <h2 className="text-base font-semibold sm:text-lg">{question}</h2>
        <p key={statusText} className="tuca-bubble-in text-xs text-muted-foreground sm:text-sm">
          {statusText}
        </p>
      </div>
    </div>
  );
}

function ResultView({
  state,
  selected,
  onSelectAgent,
  onBack,
  onAsk,
  loading,
}: {
  state: Exclude<State, { kind: "idle" }>;
  selected: SelectedAgent;
  onSelectAgent: (v: SelectedAgent) => void;
  onBack: () => void;
  onAsk: (q: string) => void;
  loading: boolean;
}) {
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
        {state.kind === "loading" && <LoadingCard question={state.question} requested={state.requested} />}
        {state.kind === "error" && (
          <Notice
            tone="error"
            agent={state.requested === "onca" ? "onca" : "tuca"}
            icon={<AlertCircle className="size-4" aria-hidden="true" />}
            title={state.question}
          >
            {state.message}
          </Notice>
        )}
        {state.kind === "answer" && <ResultCard key={state.id} question={state.question} answer={state.answer} />}
      </section>

      <section className="space-y-3 pt-2">
        <div className="flex justify-start">
          <AgentTabs selected={selected} onChange={onSelectAgent} />
        </div>
        <QuestionForm onSubmit={onAsk} loading={loading} placeholder="Faça outra pergunta…" />
      </section>
    </div>
  );
}

function Notice({
  tone,
  agent = "tuca",
  icon,
  title,
  children,
  footer,
}: {
  tone: "warn" | "error";
  agent?: AgentKey;
  icon: React.ReactNode;
  title: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
}) {
  const colors = tone === "warn" ? "border-amber-500/35 bg-amber-500/5 text-amber-800 dark:text-amber-300" : "border-red-500/35 bg-red-500/5 text-red-800 dark:text-red-300";
  return (
    <div className={`space-y-4 rounded-2xl border p-5 sm:p-6 ${colors}`}>
      <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center">
        {agent === "onca" ? (
          <Onca size={84} mood="confused" className="h-18 w-18 sm:h-22 sm:w-22" />
        ) : (
          <Tuca size={84} mood="confused" className="h-18 w-18 sm:h-22 sm:w-22" />
        )}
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
  const isOnca = answer.agente === "onca";
  const agentKey: AgentKey = isOnca ? "onca" : "tuca";

  if (answer.status === "out_of_scope") {
    return (
      <Notice tone="warn" agent={agentKey} icon={<HelpCircle className="size-4" aria-hidden="true" />} title="Fora do escopo" footer={<TechnicalTrail answer={answer} />}>
        {answer.text}
      </Notice>
    );
  }
  if (answer.status === "failed") {
    return (
      <Notice tone="error" agent={agentKey} icon={<AlertCircle className="size-4" aria-hidden="true" />} title="Não foi possível responder" footer={<TechnicalTrail answer={answer} />}>
        {answer.text}
      </Notice>
    );
  }
  if (!answer.answers_question) {
    // the model said its result answers a different question: show the sentence, never the data
    return (
      <Notice tone="warn" agent={agentKey} icon={<Info className="size-4" aria-hidden="true" />} title="A base não responde exatamente a isso" footer={<TechnicalTrail answer={answer} />}>
        {answer.text}
      </Notice>
    );
  }

  const heroIndex = answer.chart === "number" ? answer.rows[0]?.findIndex((v) => typeof v === "number") ?? -1 : -1;
  const hero = heroIndex >= 0 ? (answer.rows[0][heroIndex] as number) : null;
  const heroUnit = heroIndex >= 0 ? detectUnit(answer.columns[heroIndex], answer.sql) : "number";
  const seriesUnit = detectUnit(answer.columns[1] ?? "", answer.sql);
  const canToggle = answer.chart === "bar" || answer.chart === "line";
  const hasData = answer.rows.length > 0 && answer.chart !== "number";
  const coverageNote = isOnca ? extractCoverageNote(answer) : null;

  return (
    <article className="space-y-6 rounded-2xl border border-border bg-card p-5 shadow-xs sm:p-7">
      <div className="space-y-1.5">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
            <span className="size-1.5 rounded-full bg-emerald-500" aria-hidden="true" />
            {isOnca ? "Respondido pela Pinta" : "Respondido pelo Tuca"}
          </span>
          <span aria-hidden="true">·</span>
          <span>{isOnca ? "Obrasgov / CGU" : "Portal da Transparência"}</span>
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
              {formatCompact(hero, heroUnit)}
            </div>
            {heroUnit === "brl" && (
              <div className="font-mono text-xs text-muted-foreground">
                {formatFull(hero, heroUnit)}
              </div>
            )}
          </div>
        </div>
      )}

      {coverageNote && (
        <div className="flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/5 px-3.5 py-2.5 text-xs leading-relaxed text-foreground">
          <Info className="mt-0.5 size-3.5 shrink-0 text-amber-600 dark:text-amber-400" aria-hidden="true" />
          <span>{coverageNote}</span>
        </div>
      )}

      <div className="flex flex-col items-start gap-3 sm:flex-row sm:items-center sm:gap-4">
        {isOnca ? (
          <Onca size={80} mood="eureka" className="h-16 w-16 sm:h-20 sm:w-20" />
        ) : (
          <Tuca size={80} mood="eureka" className="h-16 w-16 sm:h-20 sm:w-20" />
        )}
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
          {view === "chart" && answer.chart === "bar" && <BarChart rows={answer.rows} label={answer.text} unit={seriesUnit} />}
          {view === "chart" && answer.chart === "line" && <LineChart rows={answer.rows} label={answer.text} unit={seriesUnit} />}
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
                  {cell(v, answer.columns[j], answer.sql)}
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
