# GUI Research and Recommendation — 2026-09-16

> **Status 2026-09-23:** the Phase-1 implementation (`apps/operator-console/`,
> `agents/shared/operator_console_schemas.py`, `tests/unit/test_operator_console.py`)
> was removed at the operator's request. This document is kept as the decision
> record; recover the code from git history if the console is revived.

## Decision

Build a **browser-based, read-only operator console** for the first release.
Use a static **React + TypeScript + Vite** single-page app, served with a small
same-origin **Python API gateway**. Keep the C++ engine's internal API on
loopback and never expose it to the browser.

This is a console for paper-session supervision, evidence review, and research
status. It is **not** an order-entry terminal and must not become a path to
live execution.

## Why this fits VOID SYSTEMS

The repository already has a useful, tested read surface:

- C++ routes for health, latency, positions, P&L, risk metrics, orders, and a
  one-shot event snapshot in
  [`apps/trading-core/engine/trading_system.h`](../apps/trading-core/engine/trading_system.h).
- Prometheus and nine Grafana dashboards, plus the existing Rich terminal
  dashboard.
- An internal API that binds only to `127.0.0.1`; its POST routes require the
  `INTERNAL_API_SECRET` header and include pause, resume, kill switch, config
  reload, promotion, and cancel operations.

The browser must not call port 18081 directly. A frontend cannot keep the
internal shared secret confidential, and a direct connection would couple the
operator UX to an API deliberately designed for local agent supervision.

The existing `/internal/events` response is labelled SSE, but the server sends
one snapshot and closes the connection. Treat it as a polling source until a
real streaming contract is deliberately designed; do not build UI logic around
an assumed persistent stream.

The dashboard audit from 2026-09-14 is also an important design constraint:
some panels were previously based on absent or misleading metrics. Every new
GUI datum must name its source and be covered by a contract test; a polished
empty or fabricated metric is worse than an omitted card.

## Recommended architecture

```text
Browser (same origin, no secrets)
        |
        | GET /api/v1/*              Phase 1: read-only
        v
Operator-console gateway  <--- OIDC / RBAC only when remote access is enabled
  - response schemas
  - source/freshness envelope
  - bounded polling and fan-out
  - audit log for future requests
        |
        | loopback HTTP; INTERNAL_API_SECRET remains server-side
        v
C++ engine :18081 (unchanged, loopback-only)
        |
        +--> Prometheus / Grafana retain long-horizon monitoring and alerts
```

The gateway is an anti-corruption layer, not a second trading engine. It may
read and normalize existing data, but it must not calculate risk, override
risk state, write `config.yaml`, or submit an order.

## Stack

| Layer | Choice | Reason |
| --- | --- | --- |
| Web application | React 19 + TypeScript in strict mode | Mature component model and strong types for dense data UIs. |
| Build and delivery | Vite static build | No server rendering, SEO, or public-site need; deploy immutable static assets with a small attack surface. |
| UI and tables | Material UI + MUI X Data Grid Community | Accessible, React-native components and an MIT-licensed grid for the small operational tables. Use server pagination for research tables; Community grid pages are capped at 100 rows. |
| Charts | Lightweight Charts for candles/price panes; MUI X Charts Community for ordinary lines/bars | Keep market charting focused and fast; include the required TradingView attribution in the in-app About page. |
| Server-state | TanStack Query | Explicit freshness, polling, retries, cache invalidation, and error state rather than ad-hoc component fetches. |
| Gateway | FastAPI + Pydantic, using the existing `InternalAPIClient` | Python is already the control/monitoring language. The gateway introduces one deliberate dependency and must be pinned in `intelligence/agents/requirements.txt` only after approval. |
| Tests | Vitest + React Testing Library; Playwright; gateway contract tests | Unit, accessibility, browser-flow, and source-schema coverage. |
| Long-term telemetry | Existing Prometheus, Grafana, and alerting | Preserve the current observability system; the console is not a replacement for alerts or historical PromQL. |

Use a single package manager and lockfile (recommend `pnpm`) under
`apps/operator-console/`. Do not add Next.js, Electron, a separate Node backend,
or a database in the first release.

## Alternatives considered

| Option | Verdict | Why |
| --- | --- | --- |
| React/Vite static console | **Choose** | Fits a same-host, data-dense, read-only application without SSR or a Node production runtime. |
| Next.js | Do not start here | Its server/runtime, cache, and routing features add operational surface without a current need for SSR, public pages, or server actions. |
| Grafana only | Keep, do not extend as the operator workflow | Excellent for metric history and alerts, but weak for one coherent session state, schema-bound API records, and guarded operational workflows. |
| Streamlit/Dash | Reject for the console | Good for disposable research notebooks; not a good long-lived, keyboard-efficient, densely tabular operator surface. |
| Tauri/Electron | Defer | A native shell may be useful for a later single-machine kiosk, but adds desktop release, signing, and update work before the browser UX is proven. |
| Qt/C++ desktop app | Reject for now | It would pull GUI work into the safety-critical core toolchain and duplicate the Python/HTTP operations layer. |

## Information architecture

### Phase 1: paper-session supervisor

1. **Session overview** — persistent `PAPER` banner; engine state; last update
   and source timestamp; feed freshness; risk-lock/paused state; session P&L;
   gross exposure; orders/fills/rejects.
2. **Risk and exposure** — daily loss limit usage, risk/overnight-guard reason,
   positions with quantity/mark/value, and known stale-data state. Never infer
   margin, VaR, or per-strategy DLL when the source does not publish it.
3. **Orders and fills** — current lifecycle rows and rejection reasons. This is
   an observability view, not an action table in the first release.
4. **Market and latency** — subscribed-instrument L1 cards, latency percentiles,
   message rate, feed gaps, drops, and reconnects. Candles are optional only
   when a timestamped OHLC source exists.
5. **Evidence and research** — links to the current data-quality artifact,
   approved universe, paper strategy scope, candidate/gate reports, and the
   relevant Grafana dashboard. Clearly separate `RESEARCH_CLEAN`, `PARTIAL`,
   and unavailable evidence.

Keep the default layout to one high-level session page plus focused drill-downs.
Do not reproduce the nine Grafana dashboards one-for-one; that would recreate
the current duplication the dashboard audit identified.

### Visual and interaction rules

- A fixed top strip shows mode, environment, feed state, data age, and whether
  the display is disconnected. `PAPER` must never be conveyed by colour alone.
- Every dynamic panel shows `as_of`, `received_at`, source, and a stale/error
  state. Preserve the last good value but visibly label it stale.
- Colour is secondary: use text, icons, and labels for risk states. Green is
  not proof that trading is safe; a state is healthy only when its source is
  fresh and has supplied its expected evidence.
- Use Asia/Kolkata explicitly in timestamps, include the ISO timestamp in the
  detail view, and show rupees with paise precision only where meaningful.
- Make keyboard navigation, focus order, visible focus rings, 200% zoom, and
  contrast part of the component acceptance tests.
- No celebratory P&L visual treatment. Risk, freshness, and evidence appear at
  least as prominently as P&L.

## API contract for the gateway

The UI should see a versioned, documented contract—not raw engine payloads.
Every response follows this envelope:

```json
{
  "schema_version": "v1",
  "source": "trading-core/internal/health",
  "as_of": "2026-09-16T09:15:01.234+05:30",
  "received_at": "2026-09-16T09:15:01.270+05:30",
  "stale_after_ms": 3000,
  "data": {}
}
```

Phase-1 routes are GET-only:

| Gateway route | Engine/source input | Cadence |
| --- | --- | --- |
| `/api/v1/session` | health, risk, P&L, latency | 1 second, one gateway fan-out |
| `/api/v1/positions` | positions, P&L | 2 seconds |
| `/api/v1/orders` | orders | 2 seconds |
| `/api/v1/market` | health instrument snapshot | 1 second |
| `/api/v1/evidence/*` | dated JSON/Markdown artifacts allowlisted by path | on demand / explicit refresh |
| `/api/v1/history/*` | Prometheus query facade, later | on demand; bounded range and resolution |

The gateway validates every upstream response, records an unavailable/stale
state on parse or timeout failure, and never silently substitutes zero.
Version each schema and add fixture-based contract tests using captured,
sanitized engine responses. The C++ engine remains the source of truth.

## Security and safety controls

1. **Phase 1 is read-only.** The gateway allowlist contains no POST route.
   It must never proxy `/internal/promote`, config reload, order cancel, or
   any order-placement-like API.
2. **Same-origin only.** Serve the static app and gateway together; no wildcard
   CORS. Use a restrictive CSP, `frame-ancestors 'none'`, `nosniff`,
   `Referrer-Policy: no-referrer`, and no secrets in browser storage, URLs, or
   logs.
3. **Network boundary.** Bind the phase-1 gateway to loopback. If remote
   access is later approved, put it behind TLS plus an existing organisation
   OIDC provider and an allowlisted reverse proxy; do not bind the C++ engine
   more broadly.
4. **Future controls require a separate approval.** They need server-side RBAC,
   step-up authentication, CSRF protection, mandatory reason, immutable audit
   event, explicit confirmation, and a post-action engine-state readback.
   A control request must be idempotent, rate-limited, and visible in the audit
   trail with actor and result—not merely `202 Accepted`.
5. **Kill switch is exceptional.** If a later GUI exposes it, design it as an
   emergency containment control with its own review. Resume, configuration
   reload, promotion, and live execution must never become a convenience click.
6. **WebSocket/SSE is later work.** When genuine streaming is needed, validate
   origins, authenticate and authorize every connection/action, bound message
   sizes and connections, and audit security events. Do not pass the internal
   shared secret through a browser WebSocket.

## Delivery sequence and acceptance gates

### 0. Contract and visual prototype

- Define Pydantic models and sanitized fixtures for the five read surfaces.
- Produce a static screen prototype populated only from fixtures.
- Create a source catalogue mapping every displayed field to an engine endpoint,
  Prometheus metric, or dated artifact.
- Accept only when missing, malformed, and stale states are visibly distinct
  from genuine zero/healthy values.

### 1. Read-only paper console

- Add `apps/operator-console/` and a loopback gateway under
  `intelligence/agents/` or `infrastructure/ops/` after the dependency review.
- Implement the five Phase-1 screens and the freshness envelope.
- Test TypeScript strictly, unit-test formatting/threshold logic, run Playwright
  against fixture and gateway modes, and verify no `/internal/*` engine port is
  reachable from browser code.
- Run it beside a paper engine only. It does not change `config.yaml`, engine
  mode, strategy scope, or promotion state.

### 2. Historical and research workspace

- Add bounded Prometheus history queries and report/artifact browsing.
- Link, rather than embed, Grafana first. Add embedded panels only after
  authentication, framing, and data-source behaviour are reviewed.
- Keep point-in-time/research artefacts dated and immutable in presentation.

### 3. Control-workflow decision (not implementation)

- Separate threat model, operator roles, identity-provider choice, audit-store
  retention, approval matrix, and failure/recovery drills.
- Require explicit operator approval before exposing even a paper pause or
  kill-switch control. Live controls stay out of scope.

## Explicit non-goals

- No direct broker, Upstox, or order-entry UI.
- No live-trading activation, promotion, config editing, or kill-switch action.
- No replacement for Prometheus alerts, Grafana, reconciliation, or existing
  risk gates.
- No generated strategy promotion based on a UI indicator.
- No new persistent database until multi-user audit/identity requirements are
  agreed.

## Sources consulted

- [React versions](https://react.dev/versions) — current React support line.
- [Vite guide](https://vite.dev/guide/) — static optimized production output
  and modern TypeScript workflow.
- [MUI X Data Grid](https://mui.com/x/react-data-grid/) — TypeScript grid,
  accessibility, and Community/Pro licensing boundary.
- [Lightweight Charts documentation](https://tradingview.github.io/lightweight-charts/docs/5.1)
  and [license comparison](https://www.tradingview.com/free-charting-libraries/)
  — client-side market charts, no bundled market data, and attribution
  requirement.
- [TanStack Query documentation](https://tanstack.com/query/latest/docs/framework/react/reference/functions/useQuery)
  — server-state fetch/error/background-update behaviour.
- [Playwright browser support](https://playwright.dev/docs/browsers) — Chromium,
  Firefox, and WebKit test coverage.
- [OWASP WebSocket Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/WebSocket_Security_Cheat_Sheet.html)
  — origin validation, per-message authorization, bounds, and audit logging
  for any future streaming surface.

