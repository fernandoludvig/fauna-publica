const brl = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 2 });

/** "R$ 187,3 bi" style for big amounts, full currency for small ones. */
export function compactBRL(v: number): string {
  const abs = Math.abs(v);
  const fmt = (n: number, unit: string) =>
    `R$ ${n.toLocaleString("pt-BR", { maximumFractionDigits: 1, minimumFractionDigits: n < 10 ? 1 : 0 })} ${unit}`;
  if (abs >= 1e12) return fmt(v / 1e12, "tri");
  if (abs >= 1e9) return fmt(v / 1e9, "bi");
  if (abs >= 1e6) return fmt(v / 1e6, "mi");
  if (abs >= 1e3) return fmt(v / 1e3, "mil");
  return brl.format(v);
}

export function fullBRL(v: number): string {
  return brl.format(v);
}

const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];

/** "2024-11" -> "nov/24" */
export function monthLabel(v: string): string {
  const [y, m] = v.split("-");
  return `${MESES[Number(m) - 1]}/${y.slice(2)}`;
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

export function compactNumber(v: number): string {
  const abs = Math.abs(v);
  const fmt = (n: number, unit: string) =>
    `${n.toLocaleString("pt-BR", { maximumFractionDigits: 1, minimumFractionDigits: n < 10 ? 1 : 0 })} ${unit}`;
  if (abs >= 1e9) return fmt(v / 1e9, "bi");
  if (abs >= 1e6) return fmt(v / 1e6, "mi");
  return v.toLocaleString("pt-BR", { maximumFractionDigits: 1 });
}

export function formatCompact(v: number, unit: ValueUnit): string {
  if (unit === "brl") return compactBRL(v);
  if (unit === "percent") return `${v.toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%`;
  return compactNumber(v);
}

export function formatFull(v: number, unit: ValueUnit): string {
  if (unit === "brl") return fullBRL(v);
  if (unit === "percent") return `${v.toLocaleString("pt-BR", { maximumFractionDigits: 2 })}%`;
  return v.toLocaleString("pt-BR", { maximumFractionDigits: 2 });
}

export function cell(v: unknown, column: string, sql?: string | null): string {
  if (typeof v === "number") {
    if (YEAR_COL.test(column)) return String(v);
    return formatFull(v, detectUnit(column, sql));
  }
  if (v === null || v === undefined || v === "") return "—";
  return String(v);
}
