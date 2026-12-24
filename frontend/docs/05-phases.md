# Frontend 05 — Phased implementation plan

Gates, not dates. Each phase ends green: lint + typecheck + its
verification pass against the **live backend** (Postgres + Kafka seed
running). No mocks except MSW in unit tests.

## F0 — Scaffold & plumbing
`create-next-app` (App Router, TS strict, Tailwind, ESLint) → shadcn init
→ openapi-typescript codegen script → `ApiClient` (401→refresh→retry
interceptor) → `AuthContext` (`/auth/me`) → `/login` → app shell (rail +
status bar) → `useEventStream` + live-bus zustand → status bar liveness.
**Gate:** login lands on shell with `● LIVE` SSE dot; `npm run typecheck`
clean; Playwright smoke (login → shell).

## F1 — The money loop, read-only
`/queue` (table, countdown, filters, pagination, keyboard j/k) →
`/bags/[tag]` (journey rail) → `/cases/[id]` (read-only workspace +
activity feed).
**Gate:** click through seeded scenario end-to-end; queue pills appear
when `simulation.runner` emits cases; all columns spec'd in §9 present.

## F2 — The verbs (writes)
Case transitions (ack/assign/escalate/resolve/verify) + tasks
(accept/complete) + comments + manual event entry. Optimistic mutations,
idempotency keys, rollback+toast on error, 429→`Retry-After` respect.
**Gate:** full recovery loop driven purely from UI on live backend;
security tests still green; optimistic rollback demo'd on forced error.

## F3 — Flight & overview
`/flights` list → `/flights/[id]` (header + transfer summary + bags +
grouped cases) → `/` overview cards.
**Gate:** `transfer-summary` freshness badges render `STALE` honestly;
drill-throughs land on filtered destinations.

## F4 — Analytics
`/analytics` five tabs, Recharts charts, `CoverageBadge` on every chart.
**Gate:** all five endpoints render with coverage; stale sources visibly
flagged.

## F5 — Data health & admin
`/health` (sources + quarantine + reprocess) → `/admin` CRUD.
**Gate:** quarantine row → reprocess → canonical event visible in
journey; non-admin sees no admin nav (capability guard).

## F6 — Ops-grade polish
⌘K palette, full keyboard map + `?` modal, bulk actions, `prefers-
reduced-motion`, wallboard mode (`?board=1` hides chrome on `/`),
Playwright e2e suite (login→triage→resolve→verify), README run docs.
**Gate:** e2e green; ops keyboard map complete; a11y pass (axe).

## Order rationale
Queue+journey+case (F1–F2) **is** the product — get the recovery loop
pixel-solid before the surfaces that merely point into it. Dashboards
(F3–F4) are cheap once components exist. Health/admin (F5) is
near-CRUD. Polish (F6) lands last but is budgeted, not optional —
keyboard triage is a core differentiator (Linear/PagerDuty lesson), not
chrome.

## Per-phase constants
- Regenerate `api-types.ts` whenever backend routes change (script in
  `package.json`, CI-checked later).
- No screen ships without its SSE behavior defined (pill vs in-place
  diff vs invalidation).
- Every mutation: optimistic + idempotency key + explicit error path.
- Times always dual-render UTC + station-local.
