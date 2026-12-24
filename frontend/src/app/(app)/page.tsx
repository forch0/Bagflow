"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { get } from "@/lib/api";

interface CasesPage {
  items: { id: string; status: string; priority: string | null }[];
  next_cursor: string | null;
}

function Metric({ label, value, href, accent }: { label: string; value: number | string; href: string; accent?: string }) {
  return (
    <Link
      href={href}
      className="rounded border border-[var(--border)] bg-[var(--panel)] p-4 hover:bg-[var(--hover)]"
    >
      <div className={`font-mono text-3xl tabular ${accent ?? ""}`}>{value}</div>
      <div className="mt-1 text-xs text-[var(--muted)]">{label}</div>
    </Link>
  );
}

export default function OverviewPage() {
  const open = useQuery({
    queryKey: ["cases", "open"],
    queryFn: () => get<CasesPage>("/recovery-cases?limit=200"),
  });

  const items = open.data?.items ?? [];
  const critical = items.filter((c) => c.priority === "P1_CRITICAL").length;
  const high = items.filter((c) => c.priority === "P2_HIGH").length;

  return (
    <div className="space-y-4 p-4">
      <h1 className="text-sm font-semibold tracking-wide text-[var(--muted)]">OPERATIONS OVERVIEW</h1>
      <div className="grid grid-cols-4 gap-3">
        <Metric label="Open cases" value={items.length} href="/queue" />
        <Metric label="Critical" value={critical} href="/queue?priority=P1_CRITICAL" accent="text-[var(--critical)]" />
        <Metric label="High" value={high} href="/queue?priority=P2_HIGH" accent="text-[var(--high)]" />
        <Metric label="Awaiting ack" value={items.filter((c) => c.status === "OPEN").length} href="/queue?status=OPEN" accent="text-[var(--medium)]" />
      </div>
    </div>
  );
}
