# Frontend 01 — Landscape study: what the best consoles do

BagFlow's UI is an **operations recovery console** — not a marketing site,
not a CRUD admin. The closest mature product categories are incident
consoles, SOC triage tools, mission-control displays, and dev-tool
dashboards. This doc distills ~40 reference products into the patterns
worth stealing, and maps each to a BagFlow decision.

---

## Category A — Incident & SOC triage consoles
*PagerDuty · Datadog Incidents · incident.io · FireHydrant · Splunk On-Call ·
CrowdStrike Falcon · Rapid7 · Blameless*

This is the nearest analogue: a queue of scored incidents a human must
triage, acknowledge, assign, escalate, and resolve. Exactly our case loop.

**Steal:**
- **Queue-as-inbox.** Unacknowledged items are visually "unread" (bold,
  dot indicator); acknowledging is a one-keystroke action, not a form.
- **Severity chips with strict color discipline** — CRITICAL red, HIGH
  amber, everything else neutral. Never decorative red.
- **SLA countdown in the row**, not hidden in detail. PagerDuty shows
  time-to-breach inline; we show time-to-cutoff the same way.
- **"Next unacknowledged" keyboard flow** — `j`/`k` navigate, `a`
  acknowledge, never leave the queue to triage.
- **Escalation is a visible state**, not a flag — incident.io renders the
  responder chain; we show assignment + escalation history in-line.

## Category B — Speed-obsessed dev tools
*Linear · Raycast · Superhuman · Cursor · Height*

**Steal:**
- **⌘K command palette as the primary verb surface** — Linear proved a
  palette can carry 90% of actions. Ours: jump to bag tag / flight /
  case, acknowledge, assign, filter.
- **Optimistic writes** — every PATCH applies instantly, rolls back on
  error. An ops console that waits 300ms per action feels broken.
- **Sub-100ms perceived interactions** — skeletons never for cached
  routes; TanStack Query keeps stale-while-revalidate.
- **Minimal chrome** — content is the UI; chrome shrinks to a rail +
  status bar.

## Category C — Dashboards that respect the reader
*Stripe · Grafana · Datadog · Honeycomb · Plausible · PostHog · Vercel ·
Supabase · PlanetScale*

**Steal:**
- **Honest data freshness** — Stripe/Grafana always show *when* the data
  is from. Our `data_coverage` object becomes a first-class UI element
  (badge on every analytics chart and the transfer summary).
- **Sparklines inside table rows** — Datadog's signature; our queue rows
  carry a tiny risk-score trend.
- **Drillable numbers** — every aggregate clicks through to the items
  behind it (Grafana exemplar pattern). `181 confirmed` → filtered bag
  list.
- **Calm empty states** — Stripe-style "no open cases — all journeys
  healthy," never a bare blank table.

## Category D — Mission control & ops displays
*Anduril Lattice · Palantir Foundry · NASA MCC · airport FIDS boards ·
flightaware · FlightRadar24*

**Steal:**
- **Glanceable at 3 meters** — critical numbers in 24–32px type, readable
  on a wallboard. Screen 1 doubles as the ops-room display.
- **Dark theme as default** — ops rooms are dim; FIDS boards are dark.
  Light theme is the alternate, not the default.
- **Status color = call to action** — mission-control rule: a color only
  exists to tell a human to act. Neutral grey is the dominant color.
- **Persistent top strip** — station scope, live-connection indicator,
  clock (UTC + station-local), open-critical count. Always visible.
- **Timeline rails** — Lattice/Palantir vertical event rails → our bag
  journey timeline.

## Category E — Activity feeds & timelines
*GitHub PR timeline · X/Twitter · Slack · Notion activity · Linear history*

**Steal:**
- **One unified activity stream** — GitHub's PR timeline merges comments,
  state changes, reviews, and commits into one feed. Our case feed merges
  comments + status transitions + task events + audit entries the same way.
- **"3 new events" pill** — X/Slack pattern: live updates surface as a
  non-janky pill the user clicks to fold in, instead of rows teleporting
  under the cursor. Critical for a live queue.
- **Relative time + absolute on hover** — `3m ago` in text,
  `18:41:04 UTC` in tooltip.
- **Optimistic comment posting** — Slack-style, with visible retry state.

## Category F — Enterprise workflow
*Jira Service Management · ServiceNow · Zendesk · Salesforce Service Cloud*

**Steal (selectively — these are also the cautionary tales):**
- **State changes as explicit verb buttons** — `Acknowledge`, `Assign`,
  `Escalate`, `Resolve`, `Verify` match the API verbs 1:1. No generic
  "Edit" dropdown hiding the real workflow.
- **Assignment pickers** that show team + user together.
- **Don't steal:** modal wizards for everything, 40-field detail pages,
  notification storms.

## Category G — Infra & vendor consoles
*AWS Console · GCP · Cloudflare · Temporal UI · Databricks · Confluent
Cloud · MongoDB Atlas · Sentry · LaunchDarkly*

**Steal:**
- **Resource-detail pattern** — header (identity + status + key actions),
  tab strip, side metadata panel. Our case + flight detail pages.
- **Health badges with last-seen** — Cloudflare/Confluent connector
  rows → our source-health list.
- **Dead-letter/quarantine UI** — Confluent DLQ and Sentry's "discarded
  events" both show *reason + payload + reprocess action*. Direct model
  for our quarantine table.
- **JSON payload viewers** — collapsible, monospace, copy-able.

---

## The ten rules that fall out of the study

1. **The queue is the product.** Triage inbox pattern (A): bold = unack,
   countdown inline, keyboard-first, never leave the queue to work it.
2. **Time is the protagonist.** Countdowns to cut-off everywhere; all
   times dual-rendered UTC + station-local (D).
3. **Red is sacred.** Color only means "needs action" (D). Risk categories
   get reserved hues; nothing else may use them.
4. **Optimistic writes, honest reads.** Mutations apply instantly (B);
   data freshness/coverage is always visible, never faked (C).
5. **Keyboard-first triage.** `j/k` navigate, `a` ack, `e` escalate,
   `⌘K` palette, `/` search (B).
6. **Density over decoration.** These screens are stared at for 8-hour
   shifts — compact rows, no hero whitespace, no illustration budget (D).
7. **Live without jank.** SSE updates arrive as "N new" pills and in-place
   cell diffs, never reflowing the row under the cursor (E).
8. **Every number is drillable.** Aggregates link to the filtered items
   behind them (C).
9. **Verbs are buttons.** Case actions mirror API verbs exactly (F).
10. **Audit is visible.** GitHub-timeline-style activity feed on every
    case and journey (E) — the audit log isn't a separate tool.

## Reference board (for the design file)

| Product | What to screenshot |
|---|---|
| PagerDuty incidents | queue triage, severity chips, ack flow |
| Linear | ⌘K palette, inbox, density |
| incident.io | responder chain, escalation display |
| GitHub PR | unified activity timeline |
| Grafana | freshness badges, panel chrome |
| Datadog | row sparklines, status strip |
| Confluent DLQ | quarantine table + reprocess |
| FIDS board | glanceable type scale |
