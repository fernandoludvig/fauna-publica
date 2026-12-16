"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import {
  AlertCircle, ArrowLeft, ArrowUp, ArrowUpRight, BarChart3, Check, ChevronDown, ChevronUp, Copy,
  ExternalLink, Globe, HelpCircle, Info, Loader2, Moon, Search, Sparkles, Sun, Table as TableIcon, Terminal,
} from "lucide-react";
import { BarChart, LineChart } from "./Chart";
import { Onca, preloadOncaAssets } from "./Onca";
import { Tuca, preloadTucaAssets, type TucaMood } from "./Tuca";
import { cell, detectUnit, formatCompact, formatFull } from "@/lib/format";
import { MESSAGES, type Lang } from "@/lib/i18n";

const API =
  process.env.NEXT_PUBLIC_API_URL ??
  (process.env.NODE_ENV === "production" ? "https://pergunte-ao-orcamento-api.onrender.com" : "http://localhost:8000");
const REPO = "https://github.com/fernandoludvig/pergunte-ao-orcamento";
const MAX_CHARS = 300;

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
  exemplos_en?: { categoria: string; pergunta: string }[];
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

const mes = (v: string) => v.replace("-", "/");

function subscribeLang(onChange: () => void) {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-lang"] });
  return () => observer.disconnect();
}

function getLangSnapshot(): Lang {
  return document.documentElement.dataset.lang === "en" ? "en" : "pt";
}

function useLang(): Lang {
  return useSyncExternalStore(subscribeLang, getLangSnapshot, () => "pt");
}

function headerMoodFor(state: State): TucaMood {
  if (state.kind === "loading") return "thinking";
  if (state.kind === "error") return "confused";
  if (state.kind === "answer") {
    if (state.answer.status !== "ok" || !state.answer.answers_question) return "confused";
    return "eureka";
  }
  return "idle";
}

function extractCoverageNote(answer: Answer, lang: Lang): string | null {
  const cols = answer.columns.map((c) => c.toLowerCase());
  const withPayIdx = cols.findIndex((c) => c.includes("obras_com_pagamento") || c.includes("com_pagamento"));
  const totalIdx = cols.findIndex((c) => c === "total_obras" || c === "obras_total" || c.includes("obras_do_grupo"));
  const locale = lang === "en" ? "en-US" : "pt-BR";
  if (withPayIdx >= 0 && totalIdx >= 0 && answer.rows.length > 0) {
    const withPay = answer.rows.reduce((acc, r) => acc + (typeof r[withPayIdx] === "number" ? Number(r[withPayIdx]) : 0), 0);
    const total = answer.rows.reduce((acc, r) => acc + (typeof r[totalIdx] === "number" ? Number(r[totalIdx]) : 0), 0);
    if (total > 0) {
      return lang === "en"
        ? `Payment coverage: payments found for ${withPay.toLocaleString(locale)} of ${total.toLocaleString(locale)} projects (CGU payments from Jan/2023 onward).`
        : `Cobertura dos pagamentos: encontrados para ${withPay.toLocaleString(locale)} de ${total.toLocaleString(locale)} obras (pagamentos CGU de jan/2023 em diante).`;
    }
  }
  const match = answer.text.match(/[^.]*(?:pagamentos? encontrados? para|payments? found for)[^.]*\./i);
  if (match) return match[0].trim();
  return null;
}

export default function Home() {
  const lang = useLang();
  const t = MESSAGES[lang];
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
      const payload: { question: string; agente?: AgentKey; idioma: Lang } = { question, idioma: lang };
      if (target !== "auto") payload.agente = target;
      const r = await fetch(`${API}/api/ask`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(payload),
      });
      const body = await r.json();
      if (!r.ok) {
        const errKey = body.error as keyof typeof t.errors;
        setState({ kind: "error", question, message: t.errors[errKey] ?? t.errors.generic, requested: target });
        return;
      }
      setState({ kind: "answer", question, answer: body, id: Date.now() });
    } catch {
      setState({
        kind: "error",
        question,
        message: t.errors.network,
        requested: target,
      });
    }
  }

  const loading = state.kind === "loading";
  const tucaMeta = meta?.agentes?.tuca;
  const oncaMeta = meta?.agentes?.onca;
  const locale = lang === "en" ? "en-US" : "pt-BR";
  const periodoTuca = meta
    ? t.provenanceRange(mes(meta.periodo.inicio), mes(meta.periodo.fim))
    : t.provenancePeriodFallback;

  const isAttentive = inputFocused || draftLength > 0;
  const heroMood: TucaMood = isAttentive ? "curious" : "idle";
  const heroLookAt = isAttentive ? "down" : "default";

  let speechKey = `${lang}-${selected}-default`;
  let speechText: string =
    selected === "tuca"
      ? t.speechDefaultTuca
      : selected === "onca"
        ? t.speechDefaultPinta
        : t.speechDefaultAuto;

  if (pokeMessage) {
    speechKey = pokeMessage;
    speechText = pokeMessage;
  } else if (hoveringMascot === "tuca") {
    speechKey = `${lang}-hover-tuca-${selected}`;
    speechText = selected === "auto" ? t.speechHoverTucaAuto : t.speechHoverTuca;
  } else if (hoveringMascot === "onca") {
    speechKey = `${lang}-hover-onca-${selected}`;
    speechText = selected === "auto" ? t.speechHoverPintaAuto : t.speechHoverPinta;
  } else if (draftLength > 0) {
    speechKey = `${lang}-typing`;
    speechText = t.speechTyping;
  } else if (inputFocused) {
    speechKey = `${lang}-focus`;
    speechText = selected === "onca" ? t.speechFocusPinta : t.speechFocusTuca;
  }

  function handlePoke(who: AgentKey, count: number, mood: TucaMood) {
    if (mood === "confused") {
      setPokeMessage(who === "onca" ? t.dizzyPinta : t.dizzyTuca);
      return;
    }
    const lines = who === "onca" ? t.pintaPokeLines : t.tucaPokeLines;
    setPokeMessage(lines[(count - 1) % lines.length]);
  }

  const tucaExamples = (lang === "en" ? tucaMeta?.exemplos_en : tucaMeta?.exemplos) ?? meta?.exemplos ?? [];
  const oncaExamples = (lang === "en" ? oncaMeta?.exemplos_en : oncaMeta?.exemplos) ?? [];
  const examplesForTab =
    selected === "onca"
      ? oncaExamples
      : selected === "tuca"
        ? tucaExamples
        : [...tucaExamples.slice(0, 2), ...oncaExamples.slice(0, 2)];

  const placeholder =
    selected === "onca"
      ? t.placeholderPinta
      : selected === "tuca"
        ? t.placeholderTuca
        : t.placeholderAuto;

  const worksCount = oncaMeta?.registros ? oncaMeta.registros.toLocaleString(locale) : undefined;
  const provenanceText =
    selected === "onca"
      ? t.provenanceOnca(worksCount, oncaMeta?.periodo?.atualizado_em)
      : selected === "tuca"
        ? t.provenanceTuca(meta ? t.millionsLabel(meta.registros) : undefined, periodoTuca)
        : t.provenanceAuto(periodoTuca, worksCount);

  const activeHeaderMood = headerMoodFor(state);

  return (
    <div className="flex min-h-dvh flex-col overflow-x-clip bg-background text-foreground">
      <header className="sticky top-0 z-40 bg-background/85 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-5xl items-center justify-between gap-2 px-3 sm:h-16 sm:px-6">
          <button
            type="button"
            onClick={goHome}
            className="flex min-w-0 items-center gap-2 rounded-full py-1 pr-1.5 text-left transition-opacity hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:gap-2.5 sm:pr-2"
            aria-label={t.goHomeAria}
          >
            <span className="flex shrink-0 items-center -space-x-2">
              <Tuca size={30} mood={activeHeaderMood} className="ring-2 ring-background" />
              <Onca size={30} mood={activeHeaderMood} className="ring-2 ring-background" />
            </span>
            <span className="truncate text-sm font-bold tracking-tight sm:text-[15px]">{t.brand}</span>
          </button>
          <div className="flex shrink-0 items-center gap-0.5 sm:gap-1">
            <a
              href={REPO}
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center gap-1 rounded-lg px-2 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground sm:gap-1.5 sm:px-2.5 sm:text-sm"
            >
              <span>{t.code}</span>
              <ExternalLink className="size-3.5" aria-hidden="true" />
              <span className="sr-only">{t.opensNewTab}</span>
            </a>
            <LangToggle lang={lang} />
            <ThemeToggle lang={lang} />
          </div>
        </div>
      </header>

      <main className={`flex flex-1 flex-col px-3 sm:px-6 ${state.kind === "idle" ? "justify-center py-4 sm:py-10" : "py-4 sm:py-10"}`}>
        {state.kind === "idle" ? (
          <div className="mx-auto w-full max-w-2xl space-y-5 sm:space-y-7">
            <section className="flex flex-col items-center text-center">
              {selected === "auto" ? (
                <div className="flex items-end justify-center gap-1 sm:gap-3">
                  <Tuca
                    size={152}
                    mood={heroMood}
                    lookAt={heroLookAt}
                    onHoverChange={(h) => setHoveringMascot(h ? "tuca" : null)}
                    onPoke={() => openAgentChat("tuca")}
                    className="h-28 w-28 sm:h-40 sm:w-40"
                  />
                  <Onca
                    size={152}
                    mood={heroMood}
                    lookAt={heroLookAt}
                    onHoverChange={(h) => setHoveringMascot(h ? "onca" : null)}
                    onPoke={() => openAgentChat("onca")}
                    className="h-28 w-28 sm:h-40 sm:w-40"
                  />
                </div>
              ) : selected === "tuca" ? (
                <Tuca
                  size={168}
                  mood={heroMood}
                  lookAt={heroLookAt}
                  onHoverChange={(h) => setHoveringMascot(h ? "tuca" : null)}
                  onPoke={(c, m) => handlePoke("tuca", c, m)}
                  className="h-32 w-32 sm:h-44 sm:w-44"
                />
              ) : (
                <Onca
                  size={168}
                  mood={heroMood}
                  lookAt={heroLookAt}
                  onHoverChange={(h) => setHoveringMascot(h ? "onca" : null)}
                  onPoke={(c, m) => handlePoke("onca", c, m)}
                  className="h-32 w-32 sm:h-44 sm:w-44"
                />
              )}

              <div className="relative mt-2 max-w-[92vw] sm:max-w-none">
                <span
                  aria-hidden="true"
                  className="absolute -top-1 left-1/2 size-2.5 -translate-x-1/2 rotate-45 border-l border-t border-border/80 bg-card"
                />
                <p
                  key={speechKey}
                  aria-live="polite"
                  className="tuca-bubble-in relative rounded-2xl border border-border/80 bg-card px-3.5 py-1.5 text-xs leading-snug font-medium text-muted-foreground shadow-xs sm:rounded-full sm:px-4 sm:text-sm"
                >
                  {speechText}
                </p>
              </div>

              <h1 className="mt-3 text-2xl font-bold tracking-tight sm:mt-4 sm:text-4xl">
                {selected === "tuca"
                  ? t.heroTitleTuca
                  : selected === "onca"
                    ? t.heroTitlePinta
                    : t.heroTitleAuto}
              </h1>
            </section>

            <section className="space-y-3">
              <div className="flex justify-center">
                <AgentTabs selected={selected} onChange={(next) => { setSelected(next); setPokeMessage(null); }} lang={lang} />
              </div>

              <QuestionForm
                onSubmit={(q) => submit(q)}
                loading={loading}
                placeholder={placeholder}
                onFocusChange={setInputFocused}
                onDraftChange={setDraftLength}
                lang={lang}
              />

              <div className="flex flex-wrap items-center justify-center gap-x-2.5 gap-y-1 text-center text-[11px] text-muted-foreground sm:gap-x-3 sm:text-xs">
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
                      <span>{showExamples ? t.hideExamples : t.showExamples}</span>
                    </button>
                  </>
                )}
              </div>

              {showExamples && examplesForTab.length > 0 && (
                <div className="tuca-bubble-in grid grid-cols-1 gap-2 pt-1.5 sm:grid-cols-2 sm:pt-2">
                  {examplesForTab.slice(0, 4).map(({ pergunta }) => (
                    <button
                      key={pergunta}
                      type="button"
                      onClick={() => submit(pergunta)}
                      className="group flex items-center justify-between gap-2 rounded-xl border border-border/65 bg-card/60 px-3.5 py-2.5 text-left text-xs leading-snug text-foreground/90 transition-all hover:border-border hover:bg-card hover:shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring active:scale-[0.99]"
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
              lang={lang}
            />
          </div>
        )}
      </main>

      <footer className="px-3 pt-5 pb-[calc(1.5rem+env(safe-area-inset-bottom))] sm:px-6 sm:py-6">
        <div className="mx-auto flex max-w-5xl flex-col items-center justify-between gap-2 border-t border-border/60 pt-4 text-center text-[11px] leading-relaxed text-muted-foreground sm:flex-row sm:pt-5 sm:text-left sm:text-xs">
          <p>{t.footerText(meta?.baixado_em)}</p>
          <a href={REPO} target="_blank" rel="noopener noreferrer" className="inline-flex shrink-0 items-center gap-1 transition-colors hover:text-foreground">
            <span>GitHub</span>
            <ExternalLink className="size-3" aria-hidden="true" />
            <span className="sr-only">{t.opensNewTab}</span>
          </a>
        </div>
      </footer>
    </div>
  );
}

function LangToggle({ lang }: { lang: Lang }) {
  const t = MESSAGES[lang];
  function toggle() {
    const next: Lang = lang === "en" ? "pt" : "en";
    document.documentElement.dataset.lang = next;
    document.documentElement.lang = next === "en" ? "en" : "pt-BR";
    try {
      localStorage.setItem("idioma", next);
    } catch {
      // private mode: the choice lasts for this visit only
    }
  }
  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={t.langToggleAria}
      title={t.langToggleTitle}
      className="flex h-8 items-center gap-1 rounded-lg px-2 text-xs font-semibold text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <Globe className="size-3.5" aria-hidden="true" />
      <span>{t.langToggleLabel}</span>
    </button>
  );
}

function AgentTabs({ selected, onChange, lang }: { selected: SelectedAgent; onChange: (v: SelectedAgent) => void; lang: Lang }) {
  const t = MESSAGES[lang];
  const base =
    "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1.5 text-xs font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:px-3 sm:py-1";
  const active = "bg-card text-foreground shadow-xs ring-1 ring-border/80";
  const idle = "text-muted-foreground hover:text-foreground";

  return (
    <div role="tablist" aria-label={t.chooseAgentAria} className="inline-flex max-w-full items-center gap-0.5 rounded-full bg-secondary/80 p-1 sm:gap-1">
      <button type="button" role="tab" aria-selected={selected === "auto"} onClick={() => onChange("auto")} className={`${base} ${selected === "auto" ? active : idle}`}>
        <Sparkles className="size-3 shrink-0" aria-hidden="true" />
        <span>{t.tabAuto}</span>
      </button>
      <button type="button" role="tab" aria-selected={selected === "tuca"} onClick={() => onChange("tuca")} className={`${base} ${selected === "tuca" ? active : idle}`}>
        <Tuca size={18} />
        <span>
          {t.tabTuca}
          <span className="hidden sm:inline">{t.tabTucaSuffix}</span>
        </span>
      </button>
      <button type="button" role="tab" aria-selected={selected === "onca"} onClick={() => onChange("onca")} className={`${base} ${selected === "onca" ? active : idle}`}>
        <Onca size={18} />
        <span>
          {t.tabPinta}
          <span className="hidden sm:inline">{t.tabPintaSuffix}</span>
        </span>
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

function ThemeToggle({ lang }: { lang: Lang }) {
  const t = MESSAGES[lang];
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
      aria-label={dark ? t.lightModeAria : t.darkModeAria}
      title={dark ? t.lightModeTitle : t.darkModeTitle}
      className="flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {dark ? <Sun className="size-4" aria-hidden="true" /> : <Moon className="size-4" aria-hidden="true" />}
    </button>
  );
}

function QuestionForm({
  onSubmit,
  loading,
  placeholder,
  onFocusChange,
  onDraftChange,
  lang,
}: {
  onSubmit: (q: string) => void;
  loading: boolean;
  placeholder?: string;
  onFocusChange?: (focused: boolean) => void;
  onDraftChange?: (length: number) => void;
  lang: Lang;
}) {
  const t = MESSAGES[lang];
  const [question, setQuestion] = useState("");
  const canSubmit = !loading && question.trim().length > 0;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(question);
      }}
      className="flex items-center gap-2 rounded-2xl border border-border bg-card p-1.5 pl-3 shadow-[0_6px_28px_rgba(26,25,25,0.06)] transition-all focus-within:border-ring/70 focus-within:ring-2 focus-within:ring-ring/25 dark:shadow-[0_6px_28px_rgba(0,0,0,0.32)] sm:pl-4"
    >
      <Search className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      <label htmlFor="question-input" className="sr-only">{t.inputLabel}</label>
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
        placeholder={placeholder ?? t.placeholderTuca}
        autoComplete="off"
        className="h-10 min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-muted-foreground/75 sm:h-11 sm:text-[15px]"
      />
      {question.length > 0 && (
        <span className="hidden shrink-0 font-mono text-[11px] text-muted-foreground/80 sm:inline">
          {question.length}/{MAX_CHARS}
        </span>
      )}
      <button
        type="submit"
        disabled={!canSubmit}
        aria-label={t.askButton}
        className="flex size-10 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-primary text-sm font-medium text-primary-foreground transition-all hover:opacity-95 active:scale-[0.98] disabled:opacity-40 sm:h-11 sm:w-auto sm:px-4"
      >
        {loading ? (
          <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        ) : (
          <ArrowUp className="size-4" aria-hidden="true" />
        )}
        <span className="hidden sm:inline">{loading ? t.searchingButton : t.askButton}</span>
      </button>
    </form>
  );
}

function LoadingCard({ question, requested, lang }: { question: string; requested: SelectedAgent; lang: Lang }) {
  const t = MESSAGES[lang];
  const [step, setStep] = useState(0);
  const [nudge, setNudge] = useState<string | null>(null);
  const steps = t.loadingSteps[requested];

  useEffect(() => {
    const id = window.setInterval(() => {
      setStep((s) => (s + 1) % steps.length);
    }, 2400);
    return () => window.clearInterval(id);
  }, [steps.length]);

  useEffect(() => {
    if (!nudge) return;
    const tId = window.setTimeout(() => setNudge(null), 1800);
    return () => window.clearTimeout(tId);
  }, [nudge]);

  const statusText = nudge ?? steps[step];

  return (
    <div className="flex flex-col items-center space-y-4 rounded-2xl border border-border bg-card px-6 py-12 text-center shadow-xs">
      {requested === "onca" ? (
        <Onca
          size={128}
          mood="thinking"
          onPoke={() => setNudge(t.loadingNudgePinta)}
          className="h-28 w-28 sm:h-32 sm:w-32"
        />
      ) : requested === "tuca" ? (
        <Tuca
          size={128}
          mood="thinking"
          onPoke={() => setNudge(t.loadingNudgeTuca)}
          className="h-28 w-28 sm:h-32 sm:w-32"
        />
      ) : (
        <div className="flex items-end justify-center gap-2">
          <Tuca size={108} mood="thinking" onPoke={() => setNudge(t.loadingNudgeAuto)} className="h-24 w-24 sm:h-28 sm:w-28" />
          <Onca size={108} mood="thinking" onPoke={() => setNudge(t.loadingNudgeAuto)} className="h-24 w-24 sm:h-28 sm:w-28" />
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
  lang,
}: {
  state: Exclude<State, { kind: "idle" }>;
  selected: SelectedAgent;
  onSelectAgent: (v: SelectedAgent) => void;
  onBack: () => void;
  onAsk: (q: string) => void;
  loading: boolean;
  lang: Lang;
}) {
  const t = MESSAGES[lang];
  return (
    <div className="space-y-6">
      <button
        type="button"
        onClick={onBack}
        className="-ml-2 inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-sm text-muted-foreground transition-colors hover:text-foreground"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        <span>{t.back}</span>
      </button>

      <section aria-live="polite">
        {state.kind === "loading" && <LoadingCard question={state.question} requested={state.requested} lang={lang} />}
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
        {state.kind === "answer" && <ResultCard key={state.id} question={state.question} answer={state.answer} lang={lang} />}
      </section>

      <section className="space-y-3 pt-1 sm:pt-2">
        <div className="flex justify-center sm:justify-start">
          <AgentTabs selected={selected} onChange={onSelectAgent} lang={lang} />
        </div>
        <QuestionForm onSubmit={onAsk} loading={loading} placeholder={t.placeholderFollowUp} lang={lang} />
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
    <div className={`space-y-4 rounded-2xl border p-4 sm:p-6 ${colors}`}>
      <div className="flex flex-row items-start gap-3 sm:items-center sm:gap-4">
        {agent === "onca" ? (
          <Onca size={84} mood="confused" className="h-14 w-14 shrink-0 sm:h-22 sm:w-22" />
        ) : (
          <Tuca size={84} mood="confused" className="h-14 w-14 shrink-0 sm:h-22 sm:w-22" />
        )}
        <div className="min-w-0 space-y-1">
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

function ResultCard({ question, answer, lang }: { question: string; answer: Answer; lang: Lang }) {
  const t = MESSAGES[lang];
  const [view, setView] = useState<"chart" | "table">(answer.chart === "table" ? "table" : "chart");
  const isOnca = answer.agente === "onca";
  const agentKey: AgentKey = isOnca ? "onca" : "tuca";

  if (answer.status === "out_of_scope") {
    return (
      <Notice tone="warn" agent={agentKey} icon={<HelpCircle className="size-4" aria-hidden="true" />} title={t.outOfScopeTitle} footer={<TechnicalTrail answer={answer} lang={lang} />}>
        {answer.text}
      </Notice>
    );
  }
  if (answer.status === "failed") {
    return (
      <Notice tone="error" agent={agentKey} icon={<AlertCircle className="size-4" aria-hidden="true" />} title={t.failedTitle} footer={<TechnicalTrail answer={answer} lang={lang} />}>
        {answer.text}
      </Notice>
    );
  }
  if (!answer.answers_question) {
    // the model said its result answers a different question: show the sentence, never the data
    return (
      <Notice tone="warn" agent={agentKey} icon={<Info className="size-4" aria-hidden="true" />} title={t.mismatchTitle} footer={<TechnicalTrail answer={answer} lang={lang} />}>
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
  const coverageNote = isOnca ? extractCoverageNote(answer, lang) : null;

  return (
    <article className="space-y-5 rounded-2xl border border-border bg-card p-4 shadow-xs sm:space-y-6 sm:p-7">
      <div className="space-y-1.5">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
            <span className="size-1.5 rounded-full bg-emerald-500" aria-hidden="true" />
            {isOnca ? t.answeredByPinta : t.answeredByTuca}
          </span>
          <span aria-hidden="true">·</span>
          <span>{isOnca ? t.sourcePinta : t.sourceTuca}</span>
          {answer.cached && (
            <>
              <span aria-hidden="true">·</span>
              <span>{t.cacheBadge}</span>
            </>
          )}
        </div>
        <h2 className="text-lg font-bold tracking-tight sm:text-2xl">{question}</h2>
      </div>

      {hero !== null && (
        <div className="rounded-xl bg-secondary/55 px-4 py-3.5 sm:px-6 sm:py-5">
          <div className="flex flex-col justify-between gap-1 sm:flex-row sm:items-baseline sm:gap-1.5">
            <div className="break-words font-mono text-3xl font-bold tracking-tight sm:text-5xl">
              {formatCompact(hero, heroUnit, lang)}
            </div>
            {heroUnit === "brl" && (
              <div className="font-mono text-xs text-muted-foreground">
                {formatFull(hero, heroUnit, lang)}
              </div>
            )}
          </div>
        </div>
      )}

      {coverageNote && (
        <div className="flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/5 px-3 py-2.5 text-xs leading-relaxed text-foreground sm:px-3.5">
          <Info className="mt-0.5 size-3.5 shrink-0 text-amber-600 dark:text-amber-400" aria-hidden="true" />
          <span>{coverageNote}</span>
        </div>
      )}

      <div className="flex flex-row items-start gap-3 sm:items-center sm:gap-4">
        {isOnca ? (
          <Onca size={80} mood="eureka" className="h-14 w-14 shrink-0 sm:h-20 sm:w-20" />
        ) : (
          <Tuca size={80} mood="eureka" className="h-14 w-14 shrink-0 sm:h-20 sm:w-20" />
        )}
        <p className="min-w-0 text-[15px] leading-relaxed sm:text-[17px]">{answer.text}</p>
      </div>

      {hasData && (
        <div className="space-y-3 border-t border-border/60 pt-4 sm:pt-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-medium text-muted-foreground">
              {answer.rows.length} {answer.rows.length === 1 ? t.rowSingular : t.rowPlural}
            </span>
            {canToggle && (
              <div className="flex items-center rounded-lg bg-muted p-0.5" role="group" aria-label={t.viewModeAria}>
                <ViewButton active={view === "chart"} onClick={() => setView("chart")} icon={<BarChart3 className="size-3.5" aria-hidden="true" />} label={t.viewChart} />
                <ViewButton active={view === "table"} onClick={() => setView("table")} icon={<TableIcon className="size-3.5" aria-hidden="true" />} label={t.viewTable} />
              </div>
            )}
          </div>
          {view === "chart" && answer.chart === "bar" && <BarChart rows={answer.rows} label={answer.text} unit={seriesUnit} lang={lang} />}
          {view === "chart" && answer.chart === "line" && <LineChart rows={answer.rows} label={answer.text} unit={seriesUnit} lang={lang} />}
          {(view === "table" || !canToggle) && <DataTable answer={answer} caption={`${t.tableCaptionPrefix} "${question}"`} lang={lang} />}
          {answer.truncated && (
            <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Info className="size-3.5" aria-hidden="true" />
              {t.truncatedNote}
            </p>
          )}
        </div>
      )}

      <TechnicalTrail answer={answer} lang={lang} />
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

function DataTable({ answer, caption, lang }: { answer: Answer; caption: string; lang: Lang }) {
  return (
    <div className="max-h-96 overflow-auto rounded-xl border border-border/70">
      <table className="w-full text-xs sm:text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="bg-muted/70">
            {answer.columns.map((c) => (
              <th key={c} scope="col" className="sticky top-0 whitespace-nowrap bg-muted/95 px-2.5 py-2 text-left text-[10px] font-semibold uppercase tracking-wider text-muted-foreground backdrop-blur-xs sm:px-3 sm:text-[11px]">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {answer.rows.map((r, i) => (
            <tr key={i} className="border-t border-border/60 transition-colors hover:bg-muted/35">
              {r.map((v, j) => (
                <td key={j} className={`px-2.5 py-2 sm:px-3 ${typeof v === "number" ? "whitespace-nowrap text-right font-mono text-xs tabular-nums" : "max-w-[13rem] sm:max-w-none"}`}>
                  {cell(v, answer.columns[j], answer.sql, lang)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TechnicalTrail({ answer, lang }: { answer: Answer; lang: Lang }) {
  const t = MESSAGES[lang];
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const tries = answer.attempts === 1 ? t.attemptSingular : t.attemptPlural(answer.attempts);
  const cost = answer.cached ? t.cacheCost : `US$ ${answer.cost_usd.toFixed(4)}`;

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
          <span className="font-medium text-foreground">{t.sqlAndCost}</span>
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
            <span>{t.techNote}</span>
            {answer.sql && (
              <button
                type="button"
                onClick={copy}
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                aria-label={t.copySqlAria}
              >
                {copied ? <Check className="size-3 text-emerald-600" aria-hidden="true" /> : <Copy className="size-3" aria-hidden="true" />}
                <span>{copied ? t.copiedSql : t.copySql}</span>
              </button>
            )}
          </div>
          <pre className="overflow-x-auto rounded-lg border border-border/70 bg-muted/60 p-3 font-mono text-xs leading-relaxed">
            <code>{answer.sql ?? t.noQueryExecuted}</code>
          </pre>
        </div>
      )}
    </div>
  );
}
