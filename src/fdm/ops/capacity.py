"""
Serving capacity through the peak, minute by minute. The service time per request comes from the Go gateway's load
test; traffic and prices are assumptions at full scale. Each policy decides how many replicas run; queueing (Erlang C
over all cores) turns load into p99 latency; anything over capacity is an error, or a precomputed carousel when the
policy sheds load. Output: minutes outside the latency SLO, errors, fallbacks and the bill.
"""
from __future__ import annotations

import math

import numpy as np

from fdm.lib.keyed import rng


def traffic(cfg: dict, wcfg: dict, days: tuple[int, int], seed: int) -> np.ndarray:
    """Requests per second for every minute of the window."""
    r = rng(seed, "traffic")
    hp = np.array(wcfg["hours"], float)
    hp = hp / hp.max()
    out = []
    for d in range(*days):
        f = wcfg["peak"]["traffic_factor"] if d in wcfg["peak"]["days"] else 1.0
        minute = np.repeat(hp, 60)
        # smooth the hourly profile and add minute noise
        minute = np.convolve(np.concatenate([minute[-30:], minute, minute[:30]]), np.ones(61) / 61, "valid")[:1440]
        lam = cfg["normal_peak_rps"] * f * minute * np.exp(r.normal(0, 0.04, 1440))
        if d == wcfg["drop"]["day"]:
            m0 = wcfg["drop"]["hour"] * 60
            lam[m0:m0 + cfg["drop_spike"]["minutes"]] *= cfg["drop_spike"]["factor"]
        if d in wcfg["peak"]["days"]:
            for hh in cfg["push_spikes"]["hours"]:
                lam[hh * 60:hh * 60 + cfg["push_spikes"]["minutes"]] *= cfg["push_spikes"]["factor"]
        out.append(lam)
    return np.concatenate(out)


def erlang_c(c: int, a: float) -> float:
    """Probability of waiting in M/M/c with offered load a (in servers)."""
    if a >= c:
        return 1.0
    inv_b = 1.0
    for k in range(1, c + 1):           # Erlang B by recursion, stable for large c
        inv_b = 1 + inv_b * k / a
    b = 1 / inv_b
    return b / (1 - (a / c) * (1 - b))


def p99_ms(lam: float, cores: int, service_ms: float) -> float:
    mu = 1000 / service_ms
    a = lam / mu
    if a >= cores:
        return math.inf
    pw = erlang_c(cores, a)
    if pw <= 0.01:
        return service_ms * 2.0          # waiting is rare; p99 is the service tail (assumed 2x the mean)
    return service_ms * 2.0 + 1000 * math.log(pw / 0.01) / (cores * mu - lam)


def prescale_floor(cfg: dict, wcfg: dict, day: int, minute: int, per_replica: float) -> int:
    """Scheduled floor for known events: the peak day's opening hours, and each planned spike (push campaigns, a
    limited drop) from a little before it starts, sized from the forecast."""
    pc, h = cfg["prescale"], cfg["hpa"]
    hp = np.array(wcfg["hours"], float)
    hp = hp / hp.max()
    hour = minute // 60
    floor = 0
    tf = wcfg["peak"]["traffic_factor"]
    if day in wcfg["peak"]["days"] and pc["start_hour"] <= hour < pc["end_hour"]:
        floor = math.ceil(cfg["normal_peak_rps"] * tf * hp[hour] * pc["forecast_factor"] / (per_replica * h["target_utilisation"]))
    spikes = []
    if day in wcfg["peak"]["days"]:
        spikes += [(hh * 60, cfg["push_spikes"]["minutes"], cfg["push_spikes"]["factor"] * tf) for hh in cfg["push_spikes"]["hours"]]
    if day == wcfg["drop"]["day"]:
        spikes.append((wcfg["drop"]["hour"] * 60, cfg["drop_spike"]["minutes"], cfg["drop_spike"]["factor"] * (tf if day in wcfg["peak"]["days"] else 1)))
    for m0, dur, f in spikes:
        if m0 - pc["lead_min"] <= minute < m0 + dur + 10:
            hh = m0 // 60
            want = cfg["normal_peak_rps"] * f * hp[hh] * pc["forecast_factor"] / (per_replica * pc["spike_utilisation"])
            floor = max(floor, math.ceil(want))
    return floor


def simulate(policy: str, lam: np.ndarray, cfg: dict, wcfg: dict, service_ms: float, slo_ms: float, days: tuple[int, int]) -> dict:
    cpr = cfg["cores_per_replica"]
    per_replica = cpr * 1000 / service_ms
    normal = math.ceil(cfg["normal_peak_rps"] * cfg["headroom"] / per_replica)
    peak_need = math.ceil(lam.max() * cfg["headroom"] / per_replica)
    h = cfg["hpa"]
    n = normal if policy != "static_peak" else peak_need
    pending: list[tuple[int, int]] = []
    low_since = None
    breach = errors = fallback = 0
    replica_min = 0.0
    lat = np.zeros(len(lam))
    for t, x in enumerate(lam):
        day = days[0] + t // 1440
        if policy in ("hpa", "hpa_prescale", "hpa_prescale_shed"):
            floor = max(1, normal // 2)
            if policy != "hpa":
                floor = max(floor, prescale_floor(cfg, wcfg, day, t % 1440, per_replica))
            seen = lam[max(0, t - h["metrics_delay_min"])]
            want = min(h["max_replicas"], max(floor, math.ceil(seen / (per_replica * h["target_utilisation"]))))
            ready = [p for p in pending if p[0] <= t]
            n += sum(k for _, k in ready)
            pending = [p for p in pending if p[0] > t]
            coming = n + sum(k for _, k in pending)
            if want > coming:
                extra = want - coming
                fast = min(extra, h["warm_buffer_replicas"])
                pending.append((t + h["pod_start_min"], fast))
                if extra > fast:
                    pending.append((t + h["pod_start_min"] + h["node_start_min"], extra - fast))
            if want < n:
                low_since = t if low_since is None else low_since
                if t - low_since >= h["scale_down_after_min"]:
                    n, low_since = max(floor, want), None
            else:
                low_since = None
        cap = n * per_replica
        served = x
        if policy == "hpa_prescale_shed" and x > cfg["shed_at_utilisation"] * cap:
            shed = x - cfg["shed_at_utilisation"] * cap
            fallback += shed * 60
            served = x - shed
        if served >= cap:
            errors += (served - cap * 0.99) * 60
            lat[t] = cfg["timeout_ms"]
            breach += 1
        else:
            p = p99_ms(served, n * cpr, service_ms)
            lat[t] = min(p, cfg["timeout_ms"])
            breach += p > slo_ms
            if p > cfg["timeout_ms"]:
                errors += served * 60 * 0.01
        replica_min += n
    total = lam.sum() * 60
    vcpu_h = replica_min * cpr / 60
    return {"policy": policy, "minutes_over_slo": int(breach), "error_share": round(errors / total, 6),
            "fallback_share": round(fallback / total, 5), "vcpu_hours": round(vcpu_h), "cost_gbp": round(vcpu_h * cfg["gbp_per_vcpu_hour"]),
            "replicas_normal": normal, "replicas_peak_sized": peak_need, "peak_rps": round(float(lam.max())),
            "p99_ms_series_hourly": [round(float(v), 1) for v in lat.reshape(-1, 60).max(1)]}
