"""
The whole study on one split: every number in the README comes from here.

  designs     how the index and stock are kept fresh: nightly batch carousels, nightly index, nightly index with a
              stock filter, streaming upserts with a size-aware filter (35 days, a Black Friday weekend inside)
  release     three ranking candidates (one chases popularity, one has a serving bug, one is better) through three
              ways of deciding to ship, played out to the end of the window
  incident    the stock consumer crash-loops at noon during a limited drop on a peak day: no alert vs a freshness SLO
  capacity    the serving fleet through the peak, minute by minute, with the service time the Go load test measured
"""
from __future__ import annotations

import json
import time

import numpy as np

from fdm.ops import capacity as cap
from fdm.release import ladder
from fdm.study.sim import ROOT, Plan, make_world, run

DESIGNS = ["precompute", "nightly", "nightly_stock", "streaming"]
CANDIDATES = ["cand_trend", "cand_skew", "cand_better"]
PATHS = ["offline_only", "ab_conversion", "platform"]


def _summary(R: dict, mask: np.ndarray | None = None) -> dict:
    m = np.ones(len(R["day"]), bool) if mask is None else mask
    n = max(1, int(m.sum()))
    orders = R["orders"][m].sum()
    return {"sessions": int(m.sum()), "oos_slot_share": round(float(R["oos"][m].sum() / max(1, R["slots"][m].sum())), 4),
            "bag_fail_per_1k": round(1000 * float(R["bag_fail"][m].sum()) / n, 2),
            "clicks_per_session": round(float(R["clicks"][m].mean()), 4),
            "orders_per_1k": round(1000 * float(orders) / n, 1),
            "return_rate": round(float(R["returns"][m].sum() / max(1, orders)), 4),
            "net_per_1k": round(1000 * float(R["net"][m].sum()) / n, 1),
            "gross_per_1k": round(1000 * float(R["gross"][m].sum()) / n, 1)}


def _paired(a: np.ndarray, b: np.ndarray, seed: int, n_boot: int = 1000) -> dict:
    """Difference in mean per session (b - a) over the same sessions, 95% bootstrap interval, per 1,000 sessions."""
    d = b - a
    rr = np.random.default_rng(seed)
    idx = rr.integers(0, len(d), size=(n_boot, len(d)))
    boots = d[idx].mean(1)
    return {"diff_per_1k": round(1000 * float(d.mean()), 1), "lo": round(1000 * float(np.quantile(boots, 0.025)), 1),
            "hi": round(1000 * float(np.quantile(boots, 0.975)), 1)}


def study_designs(w) -> tuple[dict, dict]:
    runs, out = {}, {}
    peak = None
    for d in DESIGNS:
        r = run(w, d)
        runs[d] = r
        R = r.rec
        peak = np.isin(R["day"], w.cfg["peak"]["days"])
        new_items = w.cat.arrive_day >= 0
        out[d] = {**_summary(R), "peak": _summary(R, peak),
                  "new_item_impressions_24h": round(float(r.new_impressions[new_items].mean()), 1),
                  "new_items_shown_24h": round(float((r.new_impressions[new_items] > 0).mean()), 4),
                  "net_per_1k_by_day": [round(1000 * float(R["net"][R["day"] == k].mean()), 1) for k in range(w.days)]}
    s = runs["streaming"].rec["net"]
    out["paired"] = {f"streaming_vs_{d}": _paired(runs[d].rec["net"], s, w.seed) for d in ("precompute", "nightly", "nightly_stock")}
    out["paired"]["streaming_vs_nightly_peak"] = _paired(runs["nightly"].rec["net"][peak], s[peak], w.seed)
    return out, runs


def study_release(w, horizon: int = 25) -> dict:
    r = w.pcfg["release"]
    s0 = r["start_day"]
    base = run(w, "streaming", Plan(), (0, horizon))
    win = base.rec["day"] >= s0
    out = {"window": [s0, horizon], "baseline": _summary(base.rec, win), "candidates": {}}
    for c in CANDIDATES:
        st = ladder.stages(w, c, base.logs)
        dec = ladder.decisions(w, st)
        oracle = run(w, "streaming", Plan(candidate=c, modes={d: ("full", 1.0) for d in range(s0, horizon)}, salt=c), (0, horizon))
        truth = _paired(base.rec["net"][win], oracle.rec["net"][oracle.rec["day"] >= s0], w.seed)
        should_ship = truth["lo"] > 0
        paths = {}
        for p in PATHS:
            plan = ladder.plan_for(w, c, p, dec, horizon)
            rr = run(w, "streaming", plan, (0, horizon))
            m = rr.rec["day"] >= s0
            exposed = int(((rr.rec["arm"] > 0) & m).sum())
            diff = _paired(base.rec["net"][win], rr.rec["net"][m], w.seed)
            paths[p] = {**dec[p], "net_vs_prod": diff, "sessions_exposed": exposed,
                        "exposed_share": round(exposed / max(1, int(m.sum())), 4),
                        "right_call": bool(dec[p]["ship"] == should_ship), **_summary(rr.rec, m)}
        out["candidates"][c] = {"stages": st, "oracle_net_vs_prod": truth, "should_ship": bool(should_ship),
                                "oracle": _summary(oracle.rec, oracle.rec["day"] >= s0), "paths": paths}
    out["right_calls"] = {p: sum(out["candidates"][c]["paths"][p]["right_call"] for c in CANDIDATES) for p in PATHS}
    out["exposed_to_wrong_model"] = {p: sum(out["candidates"][c]["paths"][p]["sessions_exposed"] for c in CANDIDATES
                                            if not out["candidates"][c]["should_ship"]) for p in PATHS}
    out["net_vs_prod_total_per_1k"] = {p: round(sum(out["candidates"][c]["paths"][p]["net_vs_prod"]["diff_per_1k"] for c in CANDIDATES), 1) for p in PATHS}
    return out


def study_incident(w) -> dict:
    inc = w.pcfg["incident"]
    d0 = inc["day"]
    days = (d0 - 3, d0 + 4)
    modes = {"clean": {}, "no_alert": {"incident": True}, "slo_alert": {"incident": True, "alerting": "slo"}}
    out, runs = {}, {}
    for k, kw in modes.items():
        r = run(w, "streaming", Plan(), days, **kw)
        runs[k] = r
        R = r.rec
        m = ((R["day"] == d0) & (R["hour"] >= inc["hour"])) | (R["day"] > d0)
        lag = np.array([max(x["lag_minutes"]) for x in r.lags])
        dayhour = [(x["day"], x["hour"]) for x in r.lags]
        stale = [(d, h) for (d, h), v in zip(dayhour, lag) if v > w.pcfg["slo"]["stock_freshness_minutes"]]
        out[k] = {**_summary(R, m), "hours_stale": len(stale), "max_lag_minutes": round(float(lag.max()), 1),
                  "alerts": r.alerts, "lag_minutes_hourly": [round(float(v), 1) for v in lag],
                  "first_stale": list(stale[0]) if stale else None}
    base = runs["clean"].rec
    m = ((base["day"] == d0) & (base["hour"] >= inc["hour"])) | (base["day"] > d0)
    for k in ("no_alert", "slo_alert"):
        R = runs[k].rec
        out[k]["vs_clean"] = {"bag_fail_extra_per_1k": round(out[k]["bag_fail_per_1k"] - out["clean"]["bag_fail_per_1k"], 2),
                              "failed_bag_adds_extra": int(R["bag_fail"][m].sum() - base["bag_fail"][m].sum()),
                              "orders_lost": int(base["orders"][m].sum() - R["orders"][m].sum()),
                              "net": _paired(base["net"][m], R["net"][m], w.seed)}
        if out[k]["alerts"]:
            a = out[k]["alerts"][0]
            out[k]["detected_after_hours"] = (a["day"] - d0) * 24 + a["hour"] - inc["hour"] + 1
    budget_min = 30 * 24 * 60 * (1 - w.pcfg["slo"]["freshness_target"])
    for k in ("no_alert", "slo_alert"):
        out[k]["freshness_budget_used"] = round(out[k]["hours_stale"] * 60 / budget_min, 2)
    out["window_days"] = list(days)
    out["budget_minutes_per_30d"] = round(budget_min)
    # what keying the hub by brand would have done on the same peak, with no incident
    rb = run(w, "streaming", Plan(), days, hub_key="brand")
    lb = np.array([max(x["lag_minutes"]) for x in rb.lags])
    out["brand_key"] = {"max_lag_minutes": round(float(lb.max()), 1), "hours_over_slo": int((lb > w.pcfg["slo"]["stock_freshness_minutes"]).sum()),
                        "item_key_max_lag_minutes": out["clean"]["max_lag_minutes"]}
    return out


def study_capacity(w, designs: dict) -> dict:
    c = w.pcfg["capacity"]
    lt_path = ROOT / "results" / "loadtest.json"
    if lt_path.exists():
        runs = json.loads(lt_path.read_text())["runs"]
        full = max(runs, key=lambda x: x["items"])
        service_ms, source = round(full["cpu_ms_per_request"], 2), f"Go load test, {full['items']:,} items"
    else:
        service_ms, source = c["service_ms_default"], "configs/platform.yml default"
    pk = w.cfg["peak"]["days"]
    days = (pk[0] - 2, pk[-1] + 2)
    lam = cap.traffic(c, w.cfg, days, w.seed)
    out = {"service_ms": service_ms, "service_source": source, "days": list(days)}
    pols = ["static_normal", "static_peak", "hpa", "hpa_prescale", "hpa_prescale_shed"]
    net_s = designs["streaming"]["peak"]["net_per_1k"] / 1000
    net_p = designs["precompute"]["peak"]["net_per_1k"] / 1000
    requests = float(lam.sum() * 60)
    for p in pols:
        r = cap.simulate(p, lam, c, w.cfg, service_ms, w.pcfg["slo"]["latency_p99_ms"], days)
        # value at risk: a failed request loses the session's value; a fallback carousel earns the batch design's value
        failed, fell_back = r["error_share"] * requests, r["fallback_share"] * requests
        r["requests_failed"] = round(failed)
        r["requests_fallback"] = round(fell_back)
        r["value_lost_gbp"] = round(failed * net_s + fell_back * (net_s - net_p))
        r["requests"] = round(requests)
        r["error_share"], r["fallback_share"] = float(r["error_share"]), float(r["fallback_share"])
        out[p] = r
    return out


def run_split(split: str) -> dict:
    t0 = time.perf_counter()
    w = make_world(split)
    res = {"split": split, "seed": w.seed, "world": {
        "days": w.days, "items_start": int(w.cfg["items_initial"]), "items_total": int(w.cat.n),
        "new_items": int((w.cat.arrive_day >= 0).sum()), "customers": int(w.cust.n), "sessions_per_day": w.cfg["sessions_per_day"],
        "peak_days": w.cfg["peak"]["days"], "peak_traffic_factor": w.cfg["peak"]["traffic_factor"]}}
    res["designs"], runs = study_designs(w)
    res["world"]["sessions"] = int(len(runs["streaming"].rec["day"]))
    res["release"] = study_release(w)
    res["incident"] = study_incident(w)
    res["capacity"] = study_capacity(w, res["designs"])
    lt = ROOT / "results" / "loadtest.json"
    res["loadtest"] = json.loads(lt.read_text()) if lt.exists() else None
    res["seconds"] = round(time.perf_counter() - t0, 1)
    return res
