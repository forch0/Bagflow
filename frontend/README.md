# BagFlow Ops Console

Real-time transfer-bag recovery console for airline operations — the frontend
to the [BagFlow backend](../backend/README.md). Dark-first, keyboard-first,
live over SSE.

## Stack

Next.js 16 (App Router, React 19, TS strict) · TanStack Query · zustand ·
Tailwind v4 · TanStack Table-free hand-rolled dense tables · Recharts ·
`@microsoft/fetch-event-source` (SSE with `Authorization` headers — native
`EventSource` can't send them) · `openapi-typescript` generated contract types.

## Run

```bash
npm install
# .env.local already points at the local API:
#   NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev        # http://localhost:3100  (port 3000 is taken by Docker Desktop)
```

Backend must be up first — see `../backend/README.md` (Postgres + Redpanda +
Redis via `docker compose`, then `make run-api / run-consumer / run-worker`).

Seed login: `controller@bagflow.dev` / `bagflow-dev`

## Verify

```bash
npx tsc --noEmit      # typecheck (strict)
npx eslint .          # lint (React 19 compiler rules on)
npx next build        # production build
npm run test:e2e      # Playwright smoke (login → shell)
```

## Screens

| Route | Purpose |
|---|---|
| `/` | **Public landing** — hero + Three.js conveyor scene, pipeline story, feature grid → CTA |
| `/home` | Overview — critical counts, source health, overdue tasks |
| `/queue` | The money screen — recovery queue, filters, `j`/`k` triage, SSE flash |
| `/cases/[id]` | Workspace — acknowledge/assign/escalate/resolve/verify, tasks, comments (idempotent) |
| `/bags/[id]` | Journey rail — milestone timeline, confidence, manual event entry |
| `/flights`, `/flights/[id]` | Departures board + flight risk detail |
| `/analytics` | Five tabs — transfer, recovery, quality, risk, bottlenecks (+`data_coverage` badge) |
| `/health` | Integration sources + quarantine with one-click reprocess |
| `/admin` | Station config, source registration (token-once), users, teams |
| `/wallboard` | Kiosk mode — full-bleed queue for the ops-floor TV |
| `/login` | Auth — rotating refresh tokens, silent re-auth on 401 |

## Keyboard

`⌘K`/`Ctrl-K` command palette · `?` shortcut map · `g` then `o/q/f/a/h` go-to ·
`j`/`k` + `↵` queue triage · `esc` close.

## Architecture

- `src/lib/api.ts` — fetch wrapper: in-memory access token, `401 → refresh →
  retry once`, problem-details → `ApiError` (with `Retry-After`), `idemKey()`
  for idempotency keys on every mutation.
- `src/lib/auth.tsx` — auth context (`/auth/me` via React Query), `can(cap)`
  capability gating.
- `src/lib/use-event-stream.ts` + `live.ts` — SSE → zustand live-bus →
  top-center coalescing pills + targeted query invalidation.
- `src/lib/api-types.ts` — generated from the live `/openapi.json`
  (regenerate: `npx openapi-typescript http://localhost:8000/openapi.json -o
  src/lib/api-types.ts`).
- `src/lib/stations.ts`, `format.ts` — UUID→airport-code resolution; all
  time/date helpers (`Date.now()` is banned in render by the React 19 purity
  linter — use these).

## Conventions

- Every mutation sends `Idempotency-Key` — verbs are safe to retry.
- Red is sacred: only `CRITICAL`/overdue gets the alarm hue; `HIGH` is amber.
- All timestamps UTC mono tabular; countdowns everywhere a deadline exists.
- Capability gating: `<Can cap="…">` or `can()` — hide, don't just disable.
