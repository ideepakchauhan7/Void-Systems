import { useEffect, useState } from "react";
import type {
  LatencyStage,
  MarketInstrument,
  OperatorSnapshot,
  Order,
  Position,
} from "./types";

const pages = ["Overview", "Market", "Positions", "Orders", "Risk", "Latency", "System"] as const;
type Page = (typeof pages)[number];

const money = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const number = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });

function formatPaise(value: number | null): string {
  return value === null ? "Unavailable" : money.format(value / 100);
}

function formatPrice(value: number): string {
  return value > 0 ? number.format(value) : "—";
}

function formatRate(value: number): string {
  return `${number.format(value * 100)}%`;
}

function formatTimestamp(value: string | null): string {
  if (!value) return "Unavailable";
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? "Unavailable" : parsed.toLocaleString("en-IN", { hour12: false });
}

function formatNanoseconds(value: number | null): string {
  if (!value) return "Unavailable";
  return formatTimestamp(new Date(value / 1_000_000).toISOString());
}

function isSnapshot(value: unknown): value is OperatorSnapshot {
  if (!value || typeof value !== "object") return false;
  const candidate = value as Partial<OperatorSnapshot>;
  return (
    candidate.schema_version === "v1" &&
    typeof candidate.received_at === "string" &&
    typeof candidate.data === "object" &&
    candidate.data !== null &&
    typeof candidate.data.session === "object" &&
    Array.isArray(candidate.data.market) &&
    Array.isArray(candidate.data.positions) &&
    Array.isArray(candidate.data.orders)
  );
}

function useSnapshot(): { snapshot: OperatorSnapshot | null; error: string | null } {
  const [snapshot, setSnapshot] = useState<OperatorSnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    let timer = 0;
    const controller = new AbortController();

    async function poll() {
      try {
        const response = await fetch("/api/v1/snapshot", {
          cache: "no-store",
          signal: controller.signal,
        });
        if (!response.ok) throw new Error(`gateway returned ${response.status}`);
        const payload: unknown = await response.json();
        if (!isSnapshot(payload)) throw new Error("gateway returned an invalid v1 snapshot");
        if (active) {
          setSnapshot(payload);
          setError(null);
        }
      } catch (cause) {
        if (active && !(cause instanceof DOMException && cause.name === "AbortError")) {
          setError(cause instanceof Error ? cause.message : "gateway unavailable");
        }
      } finally {
        if (active) timer = window.setTimeout(poll, 1000);
      }
    }

    void poll();
    return () => {
      active = false;
      controller.abort();
      window.clearTimeout(timer);
    };
  }, []);

  return { snapshot, error };
}

function StatusPill({ value }: { value: string }) {
  const tone = ["RUNNING", "HEALTHY", "NORMAL", "PAPER"].includes(value)
    ? "good"
    : ["BLOCKED", "UNAVAILABLE", "LIVE"].includes(value)
      ? "bad"
      : "warn";
  return <span className={`status status--${tone}`}>{value}</span>;
}

function MetricCard({ label, value, tone }: { label: string; value: string; tone?: "positive" | "negative" }) {
  return (
    <article className="metric-card">
      <span>{label}</span>
      <strong className={tone ? `value--${tone}` : undefined}>{value}</strong>
    </article>
  );
}

function Overview({ snapshot }: { snapshot: OperatorSnapshot }) {
  const { session, pnl, risk, unavailable } = snapshot.data;
  const pnlTone = pnl.total_pnl_paise >= 0 ? "positive" : "negative";
  const alerts = [
    session.feed_state !== "HEALTHY" ? `Market feed is ${session.feed_state.toLowerCase()}.` : null,
    session.risk_locked ? `Risk lock active${risk.kill_reason ? `: ${risk.kill_reason}` : "."}` : null,
    session.overnight_position_guard ? "Overnight position guard is active." : null,
    snapshot.gateway.error ? `Gateway: ${snapshot.gateway.error}` : null,
    unavailable.length ? `Unavailable sources: ${unavailable.join(", ")}.` : null,
  ].filter((message): message is string => Boolean(message));

  return (
    <div className="page-stack">
      <section className="metrics" aria-label="Session summary">
        <MetricCard label="Total P&L" value={formatPaise(pnl.total_pnl_paise)} tone={pnlTone} />
        <MetricCard label="Realized" value={formatPaise(pnl.realized_pnl_paise)} />
        <MetricCard label="Unrealized" value={formatPaise(pnl.unrealized_pnl_paise)} />
        <MetricCard label="Gross exposure" value={formatPaise(pnl.gross_exposure_paise)} />
        <MetricCard label="Orders" value={number.format(session.orders)} />
        <MetricCard label="Fills" value={number.format(session.fills)} />
        <MetricCard label="Rejects" value={number.format(session.rejects)} />
        <MetricCard label="Ticks / minute" value={number.format(session.tick_count_per_minute)} />
      </section>

      <section className="panel">
        <div className="panel__header">
          <div>
            <p className="eyebrow">Operator focus</p>
            <h2>Active conditions</h2>
          </div>
          <StatusPill value={alerts.length ? "ATTENTION" : "NORMAL"} />
        </div>
        {alerts.length ? (
          <ul className="alert-list">{alerts.map((alert) => <li key={alert}>{alert}</li>)}</ul>
        ) : (
          <p className="empty">No active health or risk warnings in the current snapshot.</p>
        )}
      </section>

      <section className="two-column">
        <div className="panel compact-list">
          <p className="eyebrow">Session</p>
          <h2>Trading state</h2>
          <dl>
            <div><dt>Engine</dt><dd><StatusPill value={session.engine_state} /></dd></div>
            <div><dt>Promotion</dt><dd>{session.promotion_state}</dd></div>
            <div><dt>Last market tick</dt><dd>{formatNanoseconds(session.last_tick_ns)}</dd></div>
            <div><dt>Messages</dt><dd>{number.format(session.messages)}</dd></div>
          </dl>
        </div>
        <div className="panel compact-list">
          <p className="eyebrow">Risk</p>
          <h2>Current limits</h2>
          <dl>
            <div><dt>State</dt><dd><StatusPill value={risk.state} /></dd></div>
            <div><dt>Daily loss limit</dt><dd>{formatPaise(risk.daily_loss_limit_paise)}</dd></div>
            <div><dt>Max drawdown</dt><dd>{formatPaise(pnl.max_drawdown_paise)}</dd></div>
            <div><dt>Book gaps</dt><dd>{number.format(risk.book_gaps)}</dd></div>
          </dl>
        </div>
      </section>
    </div>
  );
}

function DataTable({ children, label }: { children: React.ReactNode; label: string }) {
  return <div className="table-wrap" role="region" aria-label={label} tabIndex={0}>{children}</div>;
}

function MarketPage({ rows }: { rows: MarketInstrument[] }) {
  return (
    <section className="panel">
      <div className="panel__header"><div><p className="eyebrow">Top of book</p><h2>Market data</h2></div><span>{rows.length} instruments</span></div>
      <DataTable label="Market data table"><table><thead><tr><th>Symbol</th><th>Bid</th><th>Bid qty</th><th>Ask</th><th>Ask qty</th><th>Spread</th><th>Mid</th><th>Last</th><th>Sequence</th></tr></thead><tbody>
        {rows.map((row) => <tr key={row.symbol}><td className="symbol">{row.symbol}</td><td className="buy">{formatPrice(row.bid_price_rupees)}</td><td>{number.format(row.bid_quantity)}</td><td className="sell">{formatPrice(row.ask_price_rupees)}</td><td>{number.format(row.ask_quantity)}</td><td>{formatPrice(row.ask_price_rupees - row.bid_price_rupees)}</td><td>{formatPrice(row.mid_price_rupees)}</td><td>{formatPrice(row.last_price_rupees)}</td><td>{number.format(row.sequence)}</td></tr>)}
      </tbody></table></DataTable>
      {!rows.length && <p className="empty">Market snapshots are unavailable.</p>}
      <p className="footnote">L1 snapshots only. Volume, time-and-sales, depth and per-instrument timestamps are not exposed by the backend.</p>
    </section>
  );
}

function PositionsPage({ rows }: { rows: Position[] }) {
  return (
    <section className="panel">
      <div className="panel__header"><div><p className="eyebrow">Authoritative backend values</p><h2>Open positions</h2></div><span>{rows.length} positions</span></div>
      <DataTable label="Positions table"><table><thead><tr><th>Symbol</th><th>Quantity</th><th>Mark</th><th>Absolute market value</th><th>Per-position P&L</th></tr></thead><tbody>
        {rows.map((row) => <tr key={row.symbol}><td className="symbol">{row.symbol}</td><td className={row.quantity >= 0 ? "buy" : "sell"}>{number.format(row.quantity)}</td><td>{formatPrice(row.mark_price_rupees)}</td><td>{formatPaise(row.market_value_paise)}</td><td>{formatPaise(row.unrealized_pnl_paise)}</td></tr>)}
      </tbody></table></DataTable>
      {!rows.length && <p className="empty">No open positions, or the positions source is unavailable.</p>}
    </section>
  );
}

function OrdersPage({ rows }: { rows: Order[] }) {
  return (
    <section className="panel">
      <div className="panel__header"><div><p className="eyebrow">Open orders only</p><h2>Order blotter</h2></div><span>{rows.length} open</span></div>
      <DataTable label="Open orders table"><table><thead><tr><th>Client ID</th><th>Exchange ID</th><th>Symbol</th><th>Side</th><th>Type</th><th>Status</th><th>Price</th><th>Quantity</th><th>Filled</th><th>Remaining</th><th>Tag</th></tr></thead><tbody>
        {rows.map((row) => <tr key={row.client_order_id}><td>{row.client_order_id}</td><td>{row.exchange_order_id || "—"}</td><td className="symbol">{row.symbol}</td><td className={row.side === "BUY" ? "buy" : "sell"}>{row.side}</td><td>{row.order_type}</td><td>{row.status}</td><td>{formatPaise(row.price_paise)}</td><td>{number.format(row.quantity)}</td><td>{number.format(row.filled_quantity)}</td><td>{number.format(row.remaining_quantity)}</td><td>{row.tag || "—"}</td></tr>)}
      </tbody></table></DataTable>
      {!rows.length && <p className="empty">No open orders, or the order source is unavailable.</p>}
      <p className="footnote">Completed orders, fills, acknowledgement times and reject reasons are not exposed by the current endpoint.</p>
    </section>
  );
}

function RiskPage({ snapshot }: { snapshot: OperatorSnapshot }) {
  const { risk, pnl, session } = snapshot.data;
  return (
    <div className="page-stack">
      <section className="metrics">
        <MetricCard label="Risk state" value={risk.state} />
        <MetricCard label="Daily P&L" value={formatPaise(pnl.daily_pnl_paise)} tone={pnl.daily_pnl_paise >= 0 ? "positive" : "negative"} />
        <MetricCard label="Daily loss limit" value={formatPaise(risk.daily_loss_limit_paise)} />
        <MetricCard label="Gross exposure" value={formatPaise(pnl.gross_exposure_paise)} />
        <MetricCard label="Fill ratio" value={formatRate(risk.fill_rate)} />
        <MetricCard label="Reject ratio" value={formatRate(risk.rejection_rate)} />
        <MetricCard label="Cancel ratio" value={formatRate(risk.cancel_rate)} />
        <MetricCard label="Stale feed events" value={number.format(risk.stale_feed_events)} />
      </section>
      <section className="panel compact-list"><p className="eyebrow">Read-only status</p><h2>Risk locks</h2><dl>
        <div><dt>Trading paused</dt><dd>{session.paused ? "Yes" : "No"}</dd></div>
        <div><dt>Risk lock</dt><dd>{session.risk_locked ? "Active" : "Clear"}</dd></div>
        <div><dt>Risk lock reason</dt><dd>{risk.kill_reason || "—"}</dd></div>
        <div><dt>Overnight guard</dt><dd>{session.overnight_position_guard ? "Active" : "Clear"}</dd></div>
        <div><dt>Overnight reason</dt><dd>{risk.overnight_position_guard_reason || "—"}</dd></div>
        <div><dt>Kill-switch activations</dt><dd>{number.format(risk.kill_switches)}</dd></div>
      </dl></section>
    </div>
  );
}

function LatencyPage({ latency }: { latency: Record<string, LatencyStage> }) {
  const rows = Object.entries(latency).filter((entry): entry is [string, LatencyStage] => typeof entry[1] === "object" && entry[1] !== null && "p99_us" in entry[1]);
  return (
    <section className="panel"><div className="panel__header"><div><p className="eyebrow">Microseconds</p><h2>Engine latency</h2></div><span>{rows.length} stages</span></div>
      <DataTable label="Latency table"><table><thead><tr><th>Stage</th><th>Samples</th><th>Average</th><th>P50</th><th>P95</th><th>P99</th></tr></thead><tbody>
        {rows.map(([stage, row]) => <tr key={stage}><td className="symbol">{stage.replaceAll("_", " ")}</td><td>{number.format(row.count)}</td><td>{number.format(row.avg_us)} µs</td><td>{number.format(row.p50_us)} µs</td><td>{number.format(row.p95_us)} µs</td><td>{number.format(row.p99_us)} µs</td></tr>)}
      </tbody></table></DataTable>
      {!rows.length && <p className="empty">Latency histograms are unavailable.</p>}
    </section>
  );
}

function SystemPage({ snapshot }: { snapshot: OperatorSnapshot }) {
  const { session, unavailable } = snapshot.data;
  return (
    <section className="panel compact-list"><p className="eyebrow">Gateway and source health</p><h2>System</h2><dl>
      <div><dt>Console mode</dt><dd>READ ONLY</dd></div>
      <div><dt>Backend label</dt><dd>{snapshot.gateway.backend_url}</dd></div>
      <div><dt>Gateway cache age</dt><dd>{number.format(snapshot.gateway.cache_age_ms)} ms</dd></div>
      <div><dt>Engine</dt><dd><StatusPill value={session.engine_state} /></dd></div>
      <div><dt>Feed</dt><dd><StatusPill value={session.feed_state} /></dd></div>
      <div><dt>Snapshot as of</dt><dd>{formatTimestamp(snapshot.as_of)}</dd></div>
      <div><dt>Gateway received</dt><dd>{formatTimestamp(snapshot.received_at)}</dd></div>
      <div><dt>Unavailable sources</dt><dd>{unavailable.length ? unavailable.join(", ") : "None"}</dd></div>
      <div><dt>Gateway error</dt><dd>{snapshot.gateway.error || "None"}</dd></div>
    </dl></section>
  );
}

function CurrentPage({ page, snapshot }: { page: Page; snapshot: OperatorSnapshot }) {
  if (page === "Market") return <MarketPage rows={snapshot.data.market} />;
  if (page === "Positions") return <PositionsPage rows={snapshot.data.positions} />;
  if (page === "Orders") return <OrdersPage rows={snapshot.data.orders} />;
  if (page === "Risk") return <RiskPage snapshot={snapshot} />;
  if (page === "Latency") return <LatencyPage latency={snapshot.data.latency} />;
  if (page === "System") return <SystemPage snapshot={snapshot} />;
  return <Overview snapshot={snapshot} />;
}

export function App() {
  const [page, setPage] = useState<Page>("Overview");
  const { snapshot, error } = useSnapshot();
  const disconnected = Boolean(error) || !snapshot;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand"><span className="brand__mark">V</span><div><strong>VOID SYSTEMS</strong><small>OPERATOR CONSOLE · READ ONLY</small></div></div>
        <div className="topbar__status" aria-live="polite">
          <StatusPill value={snapshot?.data.session.mode ?? "UNKNOWN"} />
          <span><small>ENGINE</small><StatusPill value={snapshot?.data.session.engine_state ?? "UNAVAILABLE"} /></span>
          <span><small>FEED</small><StatusPill value={snapshot?.data.session.feed_state ?? "UNAVAILABLE"} /></span>
          <span><small>RISK</small><StatusPill value={snapshot?.data.risk.state ?? "UNAVAILABLE"} /></span>
          <span className="clock"><small>AS OF</small>{formatTimestamp(snapshot?.as_of ?? null)}</span>
        </div>
      </header>

      <aside className="sidebar">
        <nav aria-label="Operator console sections">
          {pages.map((item) => <button key={item} type="button" className={item === page ? "active" : ""} aria-current={item === page ? "page" : undefined} onClick={() => setPage(item)}><span>{item.slice(0, 2).toUpperCase()}</span>{item}</button>)}
        </nav>
        <div className="sidebar__footer"><span className={`connection-dot ${disconnected ? "connection-dot--bad" : ""}`} />{disconnected ? "Gateway unavailable" : `${number.format(snapshot.gateway.cache_age_ms)} ms cache age`}</div>
      </aside>

      <main>
        <div className="page-heading"><div><p className="eyebrow">Live operations</p><h1>{page}</h1></div>{snapshot?.stale && <span className="stale-banner">STALE DATA</span>}</div>
        {error && <div className="error-banner" role="alert">{error}. Last valid snapshot remains visible.</div>}
        {snapshot ? <CurrentPage page={page} snapshot={snapshot} /> : <div className="loading" role="status">Waiting for the operator-console gateway…</div>}
      </main>
    </div>
  );
}
