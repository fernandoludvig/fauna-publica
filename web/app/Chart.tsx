"use client";

import { useState } from "react";
import { formatCompact, formatFull, monthLabel, type ValueUnit } from "@/lib/format";
import type { Lang } from "@/lib/i18n";

type Row = (string | number | null)[];

export function BarChart({ rows, label, unit = "brl", lang = "pt" }: { rows: Row[]; label: string; unit?: ValueUnit; lang?: Lang }) {
  const values = rows.map((r) => Number(r[1]));
  const max = Math.max(...values.map((v) => Math.abs(v)), 1);
  const [hover, setHover] = useState<number | null>(null);
  return (
    <figure aria-label={label} className="space-y-2.5 sm:space-y-1.5">
      {rows.map((r, i) => {
        const v = values[i];
        return (
          <div
            key={i}
            className="flex flex-col gap-1 text-sm sm:grid sm:grid-cols-[minmax(0,14rem)_1fr] sm:items-center sm:gap-3"
            onMouseEnter={() => setHover(i)}
            onMouseLeave={() => setHover(null)}
            title={`${r[0]}: ${formatFull(v, unit, lang)}`}
          >
            <span className="truncate text-xs text-muted-foreground sm:text-sm" title={String(r[0])}>{String(r[0])}</span>
            <div className="flex items-center gap-2">
              <div
                className="h-4.5 rounded-r transition-opacity duration-150 sm:h-5"
                style={{
                  width: `${Math.max((Math.abs(v) / max) * 78, 1.5)}%`,
                  background: "var(--series)",
                  opacity: hover === null || hover === i ? 1 : 0.45,
                  borderTopRightRadius: 6,
                  borderBottomRightRadius: 6,
                }}
              />
              <span className="whitespace-nowrap font-mono text-xs tabular-nums text-foreground">{formatCompact(v, unit, lang)}</span>
            </div>
          </div>
        );
      })}
    </figure>
  );
}

export function LineChart({ rows, label, unit = "brl", lang = "pt" }: { rows: Row[]; label: string; unit?: ValueUnit; lang?: Lang }) {
  const W = 640, H = 240, L = 84, R = 28, T = 12, B = 28;
  const values = rows.map((r) => Number(r[1]));
  const max = Math.max(...values, 0);
  const min = Math.min(...values, 0);
  const x = (i: number) => L + (rows.length === 1 ? 0 : (i / (rows.length - 1)) * (W - L - R));
  const y = (v: number) => T + (1 - (v - min) / (max - min || 1)) * (H - T - B);
  const ticks = [min, (min + max) / 2, max];
  const [hover, setHover] = useState<number | null>(null);
  const path = values.map((v, i) => `${i ? "L" : "M"}${x(i)},${y(v)}`).join(" ");
  const every = Math.ceil(rows.length / 6);

  function updateFromClientX(el: SVGSVGElement, clientX: number) {
    const box = el.getBoundingClientRect();
    const px = ((clientX - box.left) / box.width) * W;
    const i = Math.round(((px - L) / (W - L - R)) * (rows.length - 1));
    setHover(Math.min(Math.max(i, 0), rows.length - 1));
  }

  return (
    <figure aria-label={label} className="relative">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full touch-pan-y"
        onMouseMove={(e) => updateFromClientX(e.currentTarget, e.clientX)}
        onMouseLeave={() => setHover(null)}
        onTouchStart={(e) => e.touches[0] && updateFromClientX(e.currentTarget, e.touches[0].clientX)}
        onTouchMove={(e) => e.touches[0] && updateFromClientX(e.currentTarget, e.touches[0].clientX)}
        onTouchEnd={() => setHover(null)}
        role="img"
      >
        {ticks.map((t, i) => (
          <g key={i}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="var(--grid)" strokeWidth={1} />
            <text x={L - 8} y={y(t) + 4} textAnchor="end" fontSize={11} fill="var(--ink-2)">{formatCompact(t, unit, lang)}</text>
          </g>
        ))}
        <line x1={L} x2={W - R} y1={y(Math.max(min, 0))} y2={y(Math.max(min, 0))} stroke="var(--axis)" strokeWidth={1} />
        {rows.map((r, i) =>
          i % every === 0 ? (
            <text key={i} x={x(i)} y={H - 8} textAnchor="middle" fontSize={11} fill="var(--ink-2)">{fmtX(r[0], lang)}</text>
          ) : null,
        )}
        <path d={path} fill="none" stroke="var(--series)" strokeWidth={2.2} strokeLinejoin="round" />
        {hover !== null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} stroke="var(--axis)" strokeWidth={1} />
            <circle cx={x(hover)} cy={y(values[hover])} r={4.5} fill="var(--series)" stroke="var(--surface)" strokeWidth={2} />
          </g>
        )}
      </svg>
      {hover !== null && (
        <div
          className="pointer-events-none absolute top-0 rounded-lg border border-border bg-card px-2.5 py-1.5 text-xs shadow-sm"
          style={{ left: `clamp(3.75rem, ${(x(hover) / W) * 100}%, calc(100% - 3.75rem))`, transform: "translateX(-50%)" }}
        >
          <div className="text-muted-foreground">{fmtX(rows[hover][0], lang)}</div>
          <div className="font-mono font-medium tabular-nums">{formatFull(values[hover], unit, lang)}</div>
        </div>
      )}
    </figure>
  );
}

function fmtX(v: string | number | null, lang: Lang): string {
  if (typeof v === "string" && /^\d{4}-\d{2}$/.test(v)) return monthLabel(v, lang);
  return String(v);
}
