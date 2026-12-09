import { useCallback, useEffect, useState } from "react";

/* Shapes of results/*.json as `fdm export` writes them to public/data. Only the fields the dashboard shows. */
export interface Summary {
  sessions: number; oos_slot_share: number; bag_fail_per_1k: number; orders_per_1k: number; return_rate: number;
  net_per_1k: number; clicks_per_session: number;
}
export interface DesignRow extends Summary {
  peak: Summary; new_item_impressions_24h: number; new_items_shown_24h: number; net_per_1k_by_day: number[];
}
export interface Paired { diff_per_1k: number; lo: number; hi: number }
export interface Stage { pass: boolean; [k: string]: unknown }
export interface PathOutcome extends Summary {
  ship: boolean; decided_day: number; stopped_at: string | null; net_vs_prod: Paired; sessions_exposed: number; right_call: boolean;
}
export interface Candidate {
  should_ship: boolean; oracle_net_vs_prod: Paired;
  stages: { offline: Stage & { gain: number }; shadow: Stage & { worst: string; mismatch: Record<string, number> };
    interleave: Stage & { cand_preference: number; z: number }; canary: Stage & { est_net_diff: number[]; failed: string[] };
    ab: { ship: boolean; orders_diff: number[] } };
  paths: Record<string, PathOutcome>;
}
export interface Policy {
  policy: string; minutes_over_slo: number; error_share: number; fallback_share: number; cost_gbp: number;
  requests_failed: number; value_lost_gbp: number; p99_ms_series_hourly: number[]; replicas_peak_sized: number; peak_rps: number;
}
export interface IncidentMode extends Summary {
  hours_stale: number; max_lag_minutes: number; lag_minutes_hourly: number[]; detected_after_hours?: number;
  freshness_budget_used?: number; vs_clean?: { failed_bag_adds_extra: number; orders_lost: number; net: Paired };
}
export interface Results {
  split: string;
  world: { days: number; items_start: number; items_total: number; new_items: number; customers: number; sessions: number; peak_days: number[] };
  designs: Record<string, DesignRow> & { paired: Record<string, Paired> };
  release: { window: number[]; baseline: Summary; candidates: Record<string, Candidate>; right_calls: Record<string, number>;
    exposed_to_wrong_model: Record<string, number>; net_vs_prod_total_per_1k: Record<string, number> };
  incident: { clean: IncidentMode; no_alert: IncidentMode; slo_alert: IncidentMode; window_days: number[];
    brand_key: { max_lag_minutes: number; hours_over_slo: number; item_key_max_lag_minutes: number } };
  capacity: Record<string, Policy> & { service_ms: number; service_source: string; days: number[] };
  loadtest: { runs: { items: number; cpu_ms_per_request: number; p50_ms: number; p99_ms: number; throughput_per_second: number; cores: number }[] } | null;
}

export type Load<T> = { state: "loading" } | { state: "error"; message: string } | { state: "empty" } | { state: "ready"; data: T };

export function useJson<T>(path: string, isEmpty: (d: T) => boolean = () => false): Load<T> & { retry: () => void } {
  const [load, setLoad] = useState<Load<T>>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt((a) => a + 1), []);
  useEffect(() => {
    let live = true;
    setLoad({ state: "loading" });
    fetch(path)
      .then(async (r) => {
        if (r.status === 404) { if (live) setLoad({ state: "empty" }); return; }
        if (!r.ok) throw new Error(`${path} answered HTTP ${r.status}`);
        const data = (await r.json()) as T;
        if (live) setLoad(isEmpty(data) ? { state: "empty" } : { state: "ready", data });
      })
      .catch((e: Error) => { if (live) setLoad({ state: "error", message: e.message }); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, attempt]);
  return { ...load, retry } as Load<T> & { retry: () => void };
}

export const pct = (x: number, d = 0) => `${(100 * x).toFixed(d)}%`;
export const gbp = (x: number) => `£${Math.round(x).toLocaleString("en-GB")}`;
export const signed = (x: number, d = 1) => `${x > 0 ? "+" : ""}${x.toFixed(d)}`;

export const DESIGNS = ["precompute", "nightly", "nightly_stock", "streaming"] as const;
export const DESIGN_LABEL: Record<string, string> = {
  precompute: "Nightly batch carousels", nightly: "Nightly index", nightly_stock: "Nightly index + stock filter", streaming: "Streaming, size-aware",
};
export const DESIGN_COLOUR: Record<string, string> = {
  precompute: "var(--grey-series)", nightly: "var(--sky)", nightly_stock: "#5f86c2", streaming: "var(--denim)",
};
export const PATH_LABEL: Record<string, string> = {
  offline_only: "Ship on offline metrics", ab_conversion: "Two-week A/B on conversion", platform: "Release ladder",
};
export const CAND_LABEL: Record<string, string> = {
  cand_trend: "Chases popular and hot items", cand_skew: "Better model, prices in pence at serving", cand_better: "Leans on taste, avoids likely returns",
};
export const POLICY_LABEL: Record<string, string> = {
  static_normal: "Fixed fleet, sized for a normal evening", static_peak: "Fixed fleet, sized for the peak all week",
  hpa: "Autoscaling on CPU", hpa_prescale: "Autoscaling + scheduled floors for known spikes", hpa_prescale_shed: "… + shed overflow to precomputed carousels",
};
