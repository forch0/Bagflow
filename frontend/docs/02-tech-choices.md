# Frontend 02 — Technology choices

Every choice lists the alternatives honestly considered. Principle: the
backend is spec'd (Next.js + TypeScript + Tailwind per `fullproduct.md`
§10.2); everything else is chosen for **ops-console fitness**, not fashion.

## Decisions

| Layer | Choice | Over | Why |
|---|---|---|---|
| Framework | **Next.js 15 (App Router) + TS strict** | Remix, plain Vite SPA | Spec'd; the app is auth-gated so SSR benefit is mostly shell-level — we'll lean on client components for live surfaces, RSC for static chrome |
| Server state | **TanStack Query v5** | SWR, Apollo | Mutations + optimistic updates + invalidation are the core loop; best devtools; cursor-pagination helpers |
| Live updates | **`@microsoft/fetch-event-source`** | native `EventSource`, socket.io | Native EventSource can't send `Authorization` headers; fetch-ES can, with auto-reconnect + backoff. socket.io solves a problem we don't have |
| Client state | **zustand** | Redux Toolkit, Context | Queue filters/selection live 100% client-side; Context re-renders too much, Redux is ceremony we don't need |
| Component kit | **shadcn/ui + Radix + Tailwind** | MUI, Ant Design, Mantine | MUI/AntD fight you on density; shadcn owns the code (we can tune row height to 28px) while Radix gives a11y free |
| Tables | **TanStack Table v8** | ag-grid, MUI DataGrid | The modern standard; ag-grid's free tier is heavy and its commercial features we don't need |
| Charts | **Recharts v3** + hand-rolled `MetricCard` | Tremor (npm pkg peers React ^18 only — rejected at scaffold), visx, ECharts | Tremor looked ideal but is unmaintained for React 19; Recharts v3 supports it and `MetricCard`/`Sparkline` are ~30 LoC each |
| API types | **openapi-typescript** codegen from `/openapi.json` | hand-written types, orval | Zero drift; regenerate in CI/pre-commit |
| Forms | **react-hook-form + zod** | Formik | Small surface (manual events, comments, admin CRUD) but worth validating client-side |
| Dates | **native `Intl` + thin helper** | date-fns-tz, luxon, dayjs | `Intl.DateTimeFormat` with `timeZone` covers station-local display natively — zero deps |
| Palette | **`cmdk`** | custom | The library shadcn ships; 100 LoC to a ⌘K palette |
| Tests | **Vitest + Testing Library + MSW; Playwright e2e** | Jest, Cypress | Vitest is faster + ESM-native; MSW mocks the API at network level; Playwright is the e2e standard |
| Lint/format | **ESLint (next config) + Prettier** | Biome | Biome is better but Next's ecosystem still assumes ESLint; revisit later |

## Explicit non-goals

- **No GraphQL layer.** REST + generated types is enough; BFF complexity
  isn't justified.
- **No WebSocket.** SSE is server→client only, which is all we need;
  writes go through REST.
- **No SSR data dependency.** Live data must be client-fetched anyway
  (auth + SSE); RSC renders shell/static only. This keeps auth simple:
  tokens in memory, refresh via interceptor.
- **No design system package.** Tokens live in Tailwind config; we're not
  publishing a library.

## Auth model

- Access token in memory (module scope), refresh token in
  `httpOnly`-equivalent practice: kept in memory too for the MVP
  (documented XSS trade-off), refreshed proactively at 80% TTL via
  `POST /auth/refresh`.
- 401 → silent refresh → retry once → hard logout.
- `GET /auth/me` on boot → `AuthContext` with capabilities + scopes;
  `<Can capability="cases:assign">` guards render (never security — the
  API enforces).

## SSE model

One `useEventStream()` hook → a zustand "live bus" → TanStack Query
invalidations + pill notifications per surface:

- `case.opened` → queue pill "1 new case" + overview badge
- `case.verified`/`task.*` → invalidate that case's queries
- `journey.*`/`event.*` → journey timeline pill
- Connection loss → status bar flips to `RECONNECTING` (honest liveness,
  Category C principle)

## Deployment shape

`frontend/` is a standalone Next app: `npm run dev` → `:3000`,
`NEXT_PUBLIC_API_URL=http://localhost:8000`. Dockerized later with the
rest of compose.
