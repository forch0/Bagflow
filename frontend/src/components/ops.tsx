"use client";

// Shared ops primitives — the vocabulary every screen speaks
// (docs/frontend/04-design-system.md).

const CHIP = "inline-flex items-center rounded px-1.5 py-0.5 text-[10px] font-semibold tracking-wide";

export function PriorityChip({ value }: { value: string | null }) {
  const map: Record<string, [string, string]> = {
    P1_CRITICAL: ["CRIT", "bg-[var(--critical)]/15 text-[var(--critical)]"],
    P2_HIGH: ["HIGH", "bg-[var(--high)]/15 text-[var(--high)]"],
    P3_MEDIUM: ["MED", "bg-[var(--medium)]/15 text-[var(--medium)]"],
    P4_LOW: ["LOW", "bg-[var(--low)]/15 text-[var(--low)]"],
  };
  const [label, cls] = map[value ?? ""] ?? [value ?? "—", "bg-[var(--border)] text-[var(--muted)]"];
  return <span className={`${CHIP} ${cls}`}>{label}</span>;
}

export function RiskBadge({ category, score }: { category: string | null; score?: number | null }) {
  const map: Record<string, string> = {
    CRITICAL: "text-[var(--critical)]",
    HIGH: "text-[var(--high)]",
    MEDIUM: "text-[var(--medium)]",
    LOW: "text-[var(--low)]",
  };
  return (
    <span className={`font-mono tabular ${map[category ?? ""] ?? "text-[var(--muted)]"}`}>
      {category ?? "—"}
      {score != null && <span className="text-[var(--muted)]">·{score}</span>}
    </span>
  );
}

export function ConfidenceDot({ value }: { value: string | null }) {
  const map: Record<string, [string, string]> = {
    SOURCE_CONFIRMED: ["bg-emerald-400", "source-confirmed"],
    CONFIRMED: ["bg-emerald-400", "confirmed"],
    INFERRED: ["bg-amber-400", "inferred"],
    LOW: ["bg-red-500", "low confidence"],
  };
  const [dot, label] = map[value ?? ""] ?? ["bg-slate-500", value ?? "unknown"];
  return (
    <span className="inline-flex items-center gap-1.5" title={label}>
      <span className={`h-2 w-2 rounded-full ${dot}`} />
      <span className="text-[var(--muted)]">{label}</span>
    </span>
  );
}

export function StatusChip({ value }: { value: string | null }) {
  const tone: Record<string, string> = {
    OPEN: "text-[var(--critical)]",
    ACKNOWLEDGED: "text-[var(--high)]",
    ESCALATED: "text-[var(--high)]",
    IN_PROGRESS: "text-[var(--medium)]",
    AWAITING_VERIFICATION: "text-[var(--medium)]",
    RESOLVED: "text-[var(--muted)]",
    VERIFIED: "text-emerald-400",
    RECOVERED: "text-emerald-400",
    AT_RISK: "text-[var(--high)]",
    MISSED: "text-[var(--critical)]",
  };
  return <span className={`font-mono text-[11px] ${tone[value ?? ""] ?? ""}`}>{value ?? "—"}</span>;
}
