"use client";

import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { LandingScene } from "@/components/landing-scene";

const PIPELINE = [
  { step: "01", title: "Ingest", body: "BHS scans, carrier messages, vendor feeds, manual sightings — every format normalises to canonical events. Bad data goes to quarantine, never to the timeline." },
  { step: "02", title: "Project", body: "Events fold into a per-bag journey: milestones expected, confirmed, overdue. Out-of-order delivery converges to the same truth." },
  { step: "03", title: "Score", body: "The risk engine grades every live transfer before wheels-up — time-to-cutoff, station history, event confidence — with factors a controller can actually read." },
  { step: "04", title: "Recover", body: "A case opens before the plane leaves. Acknowledge, assign, escalate, task the ramp — then verify the bag physically loaded." },
];

const FEATURES = [
  ["Live recovery queue", "Every at-risk bag ranked by time-to-cutoff. j/k triage, SSE pushes new cases to the top — the queue is the room.", "≣"],
  ["Explainable risk", "No black box. Every score ships its factors — connection too tight, scan gap, station history — so controllers trust it.", "◔"],
  ["Case workspace", "One row of verbs: acknowledge, assign, escalate, resolve, verify. Tasks, comments, full audit trail — idempotent, so double-clicks can't double-fire.", "✓"],
  ["Journey rail", "The whole truth of one bag: every milestone, every event, superseded corrections shown honestly. Log a manual sighting when the BHS goes quiet.", "◉"],
  ["Analytics with coverage", "Transfer, recovery, event-quality, risk accuracy, handoff bottlenecks — every panel badges its data coverage. No chart lies about how much it saw.", "▤"],
  ["Wallboard mode", "One URL, full-bleed, big type — the queue on the ops-floor TV.", "▦"],
  ["Real RBAC", "Capabilities + station scopes on every endpoint including SSE. Bag tags masked for non-operational roles.", "◈"],
  ["Boringly correct", "Idempotency keys on every write. At-least-once delivery handled by design, not luck.", "∞"],
];

export default function LandingPage() {
  const { me } = useAuth();
  const consoleHref = me ? "/queue" : "/login";

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--foreground)]">
      {/* hero */}
      <section className="relative flex min-h-[92vh] flex-col overflow-hidden">
        <LandingScene />
        <header className="flex items-center justify-between px-8 py-5">
          <div className="font-mono text-lg font-bold tracking-tight">BAG<span className="text-[var(--medium)]">FLOW</span></div>
          <nav className="flex items-center gap-5 font-mono text-xs text-[var(--muted)]">
            <a href="#how" className="hover:text-foreground">how it works</a>
            <a href="#features" className="hover:text-foreground">features</a>
            <Link href={consoleHref} className="rounded border border-[var(--medium)]/50 px-3 py-1.5 text-[var(--medium)] hover:bg-[var(--medium)]/10">
              {me ? "open console" : "sign in"}
            </Link>
          </nav>
        </header>

        <div className="mx-auto flex max-w-3xl flex-1 flex-col items-center justify-center px-6 pb-24 text-center">
          <div className="mb-4 font-mono text-[11px] uppercase tracking-[0.3em] text-[var(--medium)]">
            transfer-bag recovery · airline ops
          </div>
          <h1 className="text-4xl font-bold leading-tight tracking-tight md:text-5xl">
            A missed connection is known
            <span className="text-[var(--critical)]"> 45 minutes</span> before
            anyone finds out.
          </h1>
          <p className="mt-5 max-w-xl text-sm leading-relaxed text-[var(--muted)]">
            BagFlow watches every bag&apos;s journey in real time, predicts which
            transfers will fail before departure, and puts a human in the loop —
            while there&apos;s still time to fix it.
          </p>
          <div className="mt-8 flex gap-3">
            <Link href={consoleHref} className="rounded bg-[var(--medium)]/20 px-5 py-2.5 font-mono text-sm font-semibold text-[var(--medium)] hover:bg-[var(--medium)]/30">
              {me ? "Open the console →" : "Sign in to the console →"}
            </Link>
            <a href="#how" className="rounded border border-[var(--border)] px-5 py-2.5 font-mono text-sm text-[var(--muted)] hover:border-[var(--medium)]/50 hover:text-foreground">
              how it works
            </a>
          </div>
          <div className="mt-14 font-mono text-[10px] text-[var(--muted)]/70">
            events → journeys → risk → cases · live over SSE · every write idempotent
          </div>
        </div>
      </section>

      {/* pipeline */}
      <section id="how" className="border-t border-[var(--border)] px-8 py-20">
        <div className="mx-auto max-w-5xl">
          <h2 className="font-mono text-xs uppercase tracking-[0.3em] text-[var(--medium)]">the pipeline</h2>
          <p className="mt-2 max-w-xl text-xl font-semibold">
            From a barcode scan to a recovered bag — four stages, all auditable.
          </p>
          <div className="mt-10 grid gap-4 md:grid-cols-4">
            {PIPELINE.map((p) => (
              <div key={p.step} className="rounded border border-[var(--border)] bg-[var(--panel)] p-4">
                <div className="font-mono text-2xl font-bold text-[var(--medium)]/60">{p.step}</div>
                <div className="mt-1 font-mono text-sm font-semibold uppercase tracking-wide">{p.title}</div>
                <p className="mt-2 text-xs leading-relaxed text-[var(--muted)]">{p.body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* features */}
      <section id="features" className="border-t border-[var(--border)] px-8 py-20">
        <div className="mx-auto max-w-5xl">
          <h2 className="font-mono text-xs uppercase tracking-[0.3em] text-[var(--medium)]">the console</h2>
          <p className="mt-2 max-w-xl text-xl font-semibold">
            Built like an air-traffic tower for bags — dense, live, keyboard-first.
          </p>
          <div className="mt-10 grid gap-4 md:grid-cols-2 lg:grid-cols-4">
            {FEATURES.map(([title, body, icon]) => (
              <div key={title} className="rounded border border-[var(--border)] bg-[var(--panel)] p-4 transition-colors hover:border-[var(--medium)]/40">
                <div className="text-lg text-[var(--medium)]">{icon}</div>
                <div className="mt-1.5 text-sm font-semibold">{title}</div>
                <p className="mt-1.5 text-xs leading-relaxed text-[var(--muted)]">{body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* honest stats */}
      <section className="border-t border-[var(--border)] px-8 py-16">
        <div className="mx-auto grid max-w-4xl grid-cols-2 gap-6 text-center md:grid-cols-4">
          {[
            ["10", "screens — queue to wallboard"],
            ["91", "backend tests — unit to resilience"],
            ["s", "scan event → journey → open case"],
            ["100%", "of writes idempotent + audited"],
          ].map(([v, l]) => (
            <div key={l}>
              <div className="font-mono text-3xl font-bold tabular text-[var(--medium)]">{v}</div>
              <div className="mt-1 text-xs text-[var(--muted)]">{l}</div>
            </div>
          ))}
        </div>
      </section>

      {/* CTA */}
      <section className="border-t border-[var(--border)] px-8 py-20 text-center">
        <h2 className="text-2xl font-bold tracking-tight">Catch it before wheels-up.</h2>
        <p className="mx-auto mt-3 max-w-md text-sm text-[var(--muted)]">
          The queue is already watching. Sign in and see which transfers won&apos;t make it.
        </p>
        <Link href={consoleHref} className="mt-6 inline-block rounded bg-[var(--medium)]/20 px-6 py-3 font-mono text-sm font-semibold text-[var(--medium)] hover:bg-[var(--medium)]/30">
          {me ? "Open the console →" : "Sign in →"}
        </Link>
      </section>

      <footer className="border-t border-[var(--border)] px-8 py-6 font-mono text-[10px] text-[var(--muted)]/70">
        <div className="mx-auto flex max-w-5xl items-center justify-between">
          <span>BAGFLOW · FastAPI + Postgres + Kafka · Next.js + SSE</span>
          <a href="https://github.com/forch0/Bagflow" className="hover:text-foreground">github</a>
        </div>
      </footer>
    </div>
  );
}
