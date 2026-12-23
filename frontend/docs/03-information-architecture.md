# Frontend 03 — Information architecture & screens

Route map → spec §9 screens → API surface → component responsibilities.

## Routes

```
/login                        public
/                             ops overview          (Screen 1)
/queue                        recovery queue        (Screen 3)  ← default work surface
/flights                      flight list
/flights/[id]                 flight connection detail (Screen 2)
/bags/[tag]                   bag journey timeline  (Screen 4)
/cases/[id]                   case workspace        (Screen 5)
/analytics                    analytics             (Screen 6)
/health                       integration & data health (Screen 7)
/admin                        stations / sources / users / teams (Screen 7 config side)
```

`/queue` is the home of daily work; `/` is the glanceable board
(wallboard mode). Deep links matter — controllers paste bag tags and case
ids into chat constantly (GitHub lesson: every entity gets a URL).

## Shell (every authed route)

```
┌──────────────────────────────────────────────────────────────┐
│ STATUS BAR  ● LIVE   JFK · T4   3 critical   14:32:07 UTC     │
├────────┬─────────────────────────────────────────────────────┤
│ RAIL   │                                                     │
│ ▣      │   <screen>                                          │
│ Queue  │                                                     │
│ Flights│                                                     │
│ Analyt │                                                     │
│ Health │                                                     │
│ Admin  │                                                     │
│        │                                                     │
│ @ me   │                                                     │
└────────┴─────────────────────────────────────────────────────┘
   ⌘K palette   /  global search (bag tag, flight, case)
```

Status bar is sacred (Category D): SSE liveness dot, station scope,
critical-open count, dual clock. Rail is 48px icon-first, Linear-style.

## Screen → API → components

### `/` — Ops overview (S1)
Cards, not charts: `open critical/high`, `awaiting ack`, `overdue tasks`,
`at-risk flights` (top-5 list → `/flights/[id]`), `source health`
(3 dot row → `/health`), `recent changes` (activity feed slice).
APIs: `/recovery-cases?status=…`, `/flights?has_risk=true`,
`/integrations/sources`, `/tasks?overdue=true`, SSE.
Components: `MetricCard` `AtRiskFlightList` `SourceHealthStrip`
`ActivityFeed` `QueuePreview`.

### `/queue` — Recovery queue (S3) ★ the product
TanStack Table, ~28px rows, cursor pagination, server-side filter/sort.
Columns: priority chip · bag tag (mono, masked-aware) · onward flight ·
**time-to-cutoff countdown** · risk category · last confirmed event ·
confidence dot · team · case age · status.
Filters bar: station · area · flight · risk · team · status · time-remaining.
Keyboard: `j/k` rows, `a` ack, `e` escalate, `Enter` open, `x` multi-select.
SSE: "N new cases" pill; row updates diff in place (cell flash).
APIs: `GET /recovery-cases` (all filters + cursor), SSE `case.*`.
Components: `QueueTable` `CountdownCell` `RiskBadge` `ConfidenceDot`
`FilterBar` `QueuePill` `BulkActionBar`.

### `/cases/[id]` — Case workspace (S5) ★ the workbench
Header: case id · status verb buttons (`Acknowledge Assign Escalate
Resolve Verify` — only valid transitions enabled) · countdown · assignee.
Left rail: why-flagged factors, recommended next steps, last confirmed
event, outstanding evidence, tasks (+deadlines), linked bag → `/bags/[tag]`.
Main: **unified activity feed** (comments + transitions + tasks + audit —
GitHub PR timeline pattern), comment composer.
APIs: `GET /recovery-cases/{id}` (+ embedded detail), PATCH verbs,
`/tasks`, comments, SSE `case.*`.
Components: `CaseHeader` `VerbActions` `FactorList` `NextStepsCard`
`TaskList` `ActivityFeed` `CommentComposer` `EvidenceRef`.

### `/bags/[tag]` — Bag journey (S4)
Vertical milestone rail: expected → confirmed → missing → conflict,
each node = event chip (source · event_time · ingested_at · confidence ·
superseded strikethrough). Right rail: bag meta, both flights (linked),
risk history sparkline, active case → `/cases/[id]`.
APIs: `GET /bags/{tag}/journey`, `/bags/{tag}/events`,
`/bag-journeys/{id}/risk`, SSE `journey.*`.
Components: `JourneyRail` `MilestoneNode` `EventChip` `RiskSparkline`
`FlightLinkCard`.

### `/flights/[id]` — Flight detail (S2)
Header: flight id · route · status · **cut-off countdown** · per-source
freshness badges. Tabs: transfer summary (expected/confirmed/awaiting/
at-risk + risk distribution bar), bags table (→ `/bags/[tag]`), cases
(→ `/cases/[id]` grouped by status), tasks, recent events.
APIs: `GET /flights/{id}`, `/flights/{id}/transfer-summary`,
`/flights/{id}/recovery-cases`, SSE.
Components: `FlightHeader` `TransferSummaryPanel` `RiskDistribution`
`BagTable` `FreshnessBadge`.

### `/analytics` — Analytics (S6)
Tab per domain (transfer · recovery · event quality · risk · handoffs);
each chart carries a `CoverageBadge` (sources + freshness + counts —
honesty is a feature, Category C). Tremor MetricCards + bar lists +
line charts; station/period filters.
APIs: all five `/analytics/*` endpoints.
Components: `CoverageBadge` `MetricCard` `StageLatencyBars`
`RateSparkline`.

### `/health` — Integration & data health (S7)
Source table (name · type · status dot · last event · throughput spark);
quarantine table (reason · count · payload preview · **Reprocess** —
admin); `/metrics`-driven API health strip.
APIs: `/integrations/sources`, `/quarantine`, `POST
/quarantine/{id}/reprocess`, `/metrics`.
Components: `SourceHealthTable` `QuarantineTable` `PayloadViewer`
`ReprocessButton`.

### `/admin` — Config (S7 config side)
Tabs: stations (config GET/PUT), sources (list + create → shows token
once), users, teams. Plain CRUD tables + forms (RHF+zod).
APIs: `/admin/*`.

### `/login`
Email + password → `POST /auth/login`. Minimal, dark, centered card.
Real error copy ("invalid credentials", "locked out — try in N s" on 429).

## Cross-cutting surfaces

- **⌘K palette** — verbs (ack/assign…) + entities (bag tag, flight, case
  id) + screens. `cmdk`, ⌘K / Ctrl-K.
- **Global search** — `/` focuses bag-tag search → `/bags/[tag]`.
- **Status bar** — SSE state, scope, critical count, dual clock.
- **Pill layer** — all SSE "N new" pills live in one top-center stack.
- **Guards** — `<Can capability>` hides affordances; API still enforces.
