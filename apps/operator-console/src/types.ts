export type Status = "RUNNING" | "PAUSED" | "BLOCKED" | "UNAVAILABLE";

export interface SessionState {
  engine_state: Status;
  mode: string;
  paper_trade: boolean;
  promotion_state: string;
  paused: boolean;
  risk_locked: boolean;
  overnight_position_guard: boolean;
  feed_state: "HEALTHY" | "STALE" | "UNAVAILABLE";
  last_tick_ns: number | null;
  tick_count_per_minute: number;
  messages: number;
  orders: number;
  fills: number;
  rejects: number;
}

export interface PnlState {
  realized_pnl_paise: number;
  unrealized_pnl_paise: number;
  total_pnl_paise: number;
  daily_pnl_paise: number;
  max_drawdown_paise: number;
  gross_exposure_paise: number;
}

export interface RiskState {
  state: "NORMAL" | "WARNING" | "BLOCKED";
  kill_reason: string;
  overnight_position_guard_reason: string;
  daily_loss_limit_paise: number;
  rejection_rate: number;
  fill_rate: number;
  cancel_rate: number;
  book_gaps: number;
  stale_feed_events: number;
  kill_switches: number;
}

export interface MarketInstrument {
  symbol: string;
  bid_price_rupees: number;
  bid_quantity: number;
  ask_price_rupees: number;
  ask_quantity: number;
  mid_price_rupees: number;
  last_price_rupees: number;
  sequence: number;
  last_update_ns: number | null;
  volume: number | null;
}

export interface Position {
  symbol: string;
  quantity: number;
  mark_price_rupees: number;
  market_value_paise: number;
  unrealized_pnl_paise: number | null;
}

export interface Order {
  client_order_id: string;
  exchange_order_id: string;
  symbol: string;
  side: string;
  order_type: string;
  status: string;
  quantity: number;
  filled_quantity: number;
  remaining_quantity: number;
  price_paise: number;
  snapshot_timestamp_ns: number | null;
  tag: string;
  average_fill_price_paise: number | null;
  reject_reason: string | null;
}

export interface LatencyStage {
  count: number;
  total_us: number;
  avg_us: number;
  p50_us: number;
  p95_us: number;
  p99_us: number;
}

export interface GatewayState {
  cache_age_ms: number;
  backend_url: string;
  error: string | null;
  read_only: true;
}

export interface OperatorSnapshot {
  schema_version: "v1";
  source: string;
  as_of: string | null;
  received_at: string;
  stale_after_ms: number;
  stale: boolean;
  data: {
    session: SessionState;
    pnl: PnlState;
    risk: RiskState;
    market: MarketInstrument[];
    positions: Position[];
    orders: Order[];
    latency: Record<string, LatencyStage>;
    unavailable: string[];
  };
  gateway: GatewayState;
}
