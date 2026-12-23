# Frontend 04 — Design system & component inventory

Ops-console design language. Dark-first (ops rooms, FIDS boards), light
as alternate. Tailwind tokens only — no theme package.

## Design tokens

```ts
// color semantics — color means "needs action", nothing else
severity: {
  critical: "#ef4444",   // reserved — action required
  high:     "#f59e0b",
  medium:   "#38bdf8",   // informational blue, never urgent
  low:      "#94a3b8",
}
milestone: {
  expected:   "#475569",  // hollow/grey — not yet
  confirmed:  "#34d399",  // happened
  overdue:    "#f59e0b",  // late
  missing:    "#ef4444",  // expected, absent
  superseded: "#64748b",  // strikethrough
}
confidence: {
  SOURCE_CONFIRMED: "#34d399",
  INFERRED:         "#f59e0b",
  LOW:              "#ef4444",
}
surface: { bg:"#0b0f14", panel:"#111827", border:"#1f2937", hover:"#16202e" }
// light mirrors via Tailwind `dark:`; dark is DEFAULT (<html class="dark">)
```

Typography: Inter UI; **mono (JetBrains/IBM Plex Mono) for all times,
bag tags, flight numbers, ids, payloads** — tabular figures so countdowns
don't jitter. Type scale tops at 32px (wallboard numbers).

Density: queue rows `h-7`–`h-8`, 12–13px body, 4/8pt spacing only. No
rounded-2xl soft SaaS look — `rounded` (4px) everywhere.

## Component inventory

| Component | Inspiration | Notes |
|---|---|---|
| `QueueTable` | PagerDuty + TanStack | 28px rows, unack=bold, cell-flash on SSE diff |
| `CountdownCell` | PagerDuty SLA | `T-12m`, red <15m, mono tabular |
| `RiskBadge` `PriorityChip` | PagerDuty sev chips | reserved hues only |
| `ConfidenceDot` | Datadog | tooltip explains level |
| `FreshnessBadge` | Grafana | `STALE 12m` amber, `LIVE` green |
| `CoverageBadge` | Stripe honesty | sources+counts+freshness on every chart |
| `JourneyRail` `MilestoneNode` | Lattice rails | 5 milestone states above |
| `EventChip` | GitHub | source·event_time·ingested_at·confidence |
| `RiskSparkline` | Datadog row spark | score history in queue row |
| `ActivityFeed` | GitHub PR timeline | comments+transitions+tasks+audit merged |
| `VerbActions` | Jira transitions | only valid transitions enabled |
| `FactorList` `NextStepsCard` | incident.io | why-flagged + recommended steps |
| `TaskList` | incident.io | type·assignee·due countdown·state |
| `CommentComposer` | Slack | optimistic post, retry state |
| `CaseHeader` `FlightHeader` | AWS detail | identity+status+verbs+countdown |
| `SourceHealthTable` | Cloudflare conns | dot+last-seen+throughput |
| `QuarantineTable` `PayloadViewer` `ReprocessButton` | Confluent DLQ | reason+payload+reprocess |
| `MetricCard` `StageLatencyBars` | Tremor/Grafana | analytics cards |
| `FilterBar` | Linear | composable chips → query params |
| `QueuePill` | X/Slack | "3 new cases ↓" |
| `CommandPalette` | Linear ⌘K | cmdk — verbs+entities+nav |
| `StatusBar` | FIDS/mission-ctl | SSE dot·scope·critical·dual clock |
| `UserMenu` `ScopeBadge` | GitHub | role+station scope visible |
| `BulkActionBar` | Linear | multi-select ack/assign |
| `AuthGate` `<Can>` `ErrorBoundary` `EmptyState` `SkeletonTable` | — | infra |

## A11y & hard rules

- WCAG AA contrast **on dark** (severity hues chosen for it); severity
  never color-only — always chip + label.
- Focus-visible everywhere; keyboard map in `?` modal.
- `prefers-reduced-motion` kills cell-flash + pill slide.
- Every `<time>` carries `title` with absolute UTC + station-local.
- Masked bag tags render `…1234` — the mask is API-enforced, UI just
  displays.
