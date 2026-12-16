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

const MONEY = /valor|total|pago|empenh|liquid|rp_|soma|sum|gasto/i;

export function isMoneyColumn(name: string): boolean {
  return MONEY.test(name);
}

export function cell(v: unknown, column: string): string {
  if (typeof v === "number") return isMoneyColumn(column) ? fullBRL(v) : String(v);
  if (v === null || v === undefined || v === "") return "—";
  return String(v);
}
