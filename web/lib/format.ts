import type { Lang } from "./i18n";

const brlPt = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 2 });
const brlEn = new Intl.NumberFormat("en-US", { style: "currency", currency: "BRL", maximumFractionDigits: 2 });

function localeFor(lang: Lang): string {
  return lang === "en" ? "en-US" : "pt-BR";
}

/** "R$ 187,3 bi" (PT) or "R$ 187.3B" (EN) for big amounts, full currency for small ones. */
export function compactBRL(v: number, lang: Lang = "pt"): string {
  const abs = Math.abs(v);
  const locale = localeFor(lang);
  const units = lang === "en" ? ["T", "B", "M", "K"] : [" tri", " bi", " mi", " mil"];
  const fmt = (n: number, unit: string) =>
    `R$ ${n.toLocaleString(locale, { maximumFractionDigits: 1, minimumFractionDigits: n < 10 ? 1 : 0 })}${unit}`;
  if (abs >= 1e12) return fmt(v / 1e12, units[0]);
  if (abs >= 1e9) return fmt(v / 1e9, units[1]);
  if (abs >= 1e6) return fmt(v / 1e6, units[2]);
  if (abs >= 1e3) return fmt(v / 1e3, units[3]);
  return fullBRL(v, lang);
}

export function fullBRL(v: number, lang: Lang = "pt"): string {
  return (lang === "en" ? brlEn : brlPt).format(v);
}

const MESES_PT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const MESES_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2024-11" -> "nov/24" (PT) or "Nov/24" (EN) */
export function monthLabel(v: string, lang: Lang = "pt"): string {
  const [y, m] = v.split("-");
  const names = lang === "en" ? MESES_EN : MESES_PT;
  return `${names[Number(m) - 1]}/${y.slice(2)}`;
}

export type ValueUnit = "brl" | "percent" | "number";

const PERCENT = /percent|pct|taxa/i;
const EXPLICIT_MONEY = /valor|pago|empenh|liquid|rp_|gasto|reais|brl|previsto|investimento|custo|orcamento/i;
const COUNT_OR_QTY = /qtd|quant|count|contagem|obras|paralisad|paralisac|registr|populac|beneficiad|municipios|contratos|emendas|itens/i;
const YEAR_COL = /^ano$/i;

export function detectUnit(name: string, sql?: string | null): ValueUnit {
  if (PERCENT.test(name)) return "percent";
  if (EXPLICIT_MONEY.test(name)) return "brl";
  if (COUNT_OR_QTY.test(name)) return "number";
  if (/total|soma|sum/i.test(name)) {
    if (sql && /\bcount\s*\(/i.test(sql) && !/\bsum\s*\(/i.test(sql)) return "number";
    return "brl";
  }
  return "number";
}

export function isMoneyColumn(name: string, sql?: string | null): boolean {
  return detectUnit(name, sql) === "brl";
}

export function compactNumber(v: number, lang: Lang = "pt"): string {
  const abs = Math.abs(v);
  const locale = localeFor(lang);
  const units = lang === "en" ? ["B", "M"] : [" bi", " mi"];
  const fmt = (n: number, unit: string) =>
    `${n.toLocaleString(locale, { maximumFractionDigits: 1, minimumFractionDigits: n < 10 ? 1 : 0 })}${unit}`;
  if (abs >= 1e9) return fmt(v / 1e9, units[0]);
  if (abs >= 1e6) return fmt(v / 1e6, units[1]);
  return v.toLocaleString(locale, { maximumFractionDigits: 1 });
}

export function formatCompact(v: number, unit: ValueUnit, lang: Lang = "pt"): string {
  if (unit === "brl") return compactBRL(v, lang);
  if (unit === "percent") return `${v.toLocaleString(localeFor(lang), { maximumFractionDigits: 1 })}%`;
  return compactNumber(v, lang);
}

export function formatFull(v: number, unit: ValueUnit, lang: Lang = "pt"): string {
  if (unit === "brl") return fullBRL(v, lang);
  if (unit === "percent") return `${v.toLocaleString(localeFor(lang), { maximumFractionDigits: 2 })}%`;
  return v.toLocaleString(localeFor(lang), { maximumFractionDigits: 2 });
}

export function cell(v: unknown, column: string, sql?: string | null, lang: Lang = "pt"): string {
  if (typeof v === "number") {
    if (YEAR_COL.test(column)) return String(v);
    return formatFull(v, detectUnit(column, sql), lang);
  }
  if (v === null || v === undefined || v === "") return "—";
  return String(v);
}
