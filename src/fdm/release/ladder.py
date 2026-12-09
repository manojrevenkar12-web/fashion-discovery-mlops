"""
Three ways to decide whether a ranking model ships, run on the same customers and the same luck:

  offline_only    ship the day after it passes the offline check
  ab_conversion   a 50/50 A/B test for two weeks, ship if orders per session rise significantly
  platform        offline floor, then shadow (skew), interleaving, a returns-aware canary, each able to stop it

Each path is then played out to the end of the release window, so its cost is measured in real outcomes: value after
returns, and how many customer sessions saw a model that should not have shipped.
"""
from __future__ import annotations

from fdm.platform.ranking import models
from fdm.release import gates
from fdm.study.sim import Plan, run


def _days(a: int, b: int, mode: str, share: float) -> dict:
    return {d: (mode, share) for d in range(a, b)}


def stages(w, cand: str, base_logs: dict) -> dict:
    """What every stage says about a candidate, run independently (a stage is reported even if an earlier one stops it)."""
    r = w.pcfg["release"]
    M = models(w.pcfg)
    s0 = r["start_day"]
    off = gates.offline(base_logs, M[cand], M[w.pcfg["production_model"]], w.norm, r["position_bias"])
    off["pass"] = off["gain"] >= r["offline_min_gain"]
    sh = run(w, "streaming", Plan(candidate=cand, modes=_days(s0, s0 + r["shadow_days"], "shadow", 0), salt=cand), (0, s0 + r["shadow_days"]))
    sk = gates.shadow(sh.shadow_raw, r["skew_max"])
    i0 = s0 + r["shadow_days"]
    il = run(w, "streaming", Plan(candidate=cand, modes=_days(i0, i0 + r["interleave_days"], "interleave", r["interleave_share"]), salt=cand),
             (0, i0 + r["interleave_days"]))
    iv = gates.interleave(il.rec, (i0, i0 + r["interleave_days"]))
    c0 = i0 + r["interleave_days"]
    cn = run(w, "streaming", Plan(candidate=cand, modes=_days(c0, c0 + r["canary_days"], "canary", r["canary_share"]), salt=cand),
             (0, c0 + r["canary_days"]))
    cv = gates.canary(cn.rec, (c0, c0 + r["canary_days"]), r["guardrails"])
    ab = run(w, "streaming", Plan(candidate=cand, modes=_days(s0, s0 + r["ab_days"], "ab", r["ab_share"]), salt=cand), (0, s0 + r["ab_days"]))
    abv = gates.ab_conversion(ab.rec, (s0, s0 + r["ab_days"]), r["ab_alpha"])
    return {"offline": off, "shadow": sk, "interleave": iv, "canary": cv, "ab": abv,
            "days": {"offline": s0, "shadow": [s0, i0], "interleave": [i0, c0], "canary": [c0, c0 + r["canary_days"]],
                     "ab": [s0, s0 + r["ab_days"]]}}


def decisions(w, st: dict) -> dict:
    r = w.pcfg["release"]
    s0 = r["start_day"]
    out = {"offline_only": {"ship": st["offline"]["pass"], "decided_day": s0, "stopped_at": None if st["offline"]["pass"] else "offline"}}
    out["ab_conversion"] = {"ship": st["ab"]["ship"], "decided_day": s0 + r["ab_days"], "stopped_at": None if st["ab"]["ship"] else "ab"}
    stop = next((k for k in ("offline", "shadow", "interleave", "canary") if not st[k]["pass"]), None)
    end = {"offline": s0, "shadow": st["days"]["shadow"][1], "interleave": st["days"]["interleave"][1], "canary": st["days"]["canary"][1]}
    out["platform"] = {"ship": stop is None, "decided_day": end[stop] if stop else end["canary"], "stopped_at": stop}
    return out


def plan_for(w, cand: str, path: str, dec: dict, horizon: int) -> Plan:
    r = w.pcfg["release"]
    s0 = r["start_day"]
    modes: dict = {}
    d = dec[path]
    if path == "ab_conversion":
        modes.update(_days(s0, s0 + r["ab_days"], "ab", r["ab_share"]))
    elif path == "platform":
        i0, c0 = s0 + r["shadow_days"], s0 + r["shadow_days"] + r["interleave_days"]
        stop = d["stopped_at"]
        if stop not in ("offline", "shadow"):
            modes.update(_days(i0, c0, "interleave", r["interleave_share"]))
            if stop != "interleave":
                modes.update(_days(c0, c0 + r["canary_days"], "canary", r["canary_share"]))
    if d["ship"]:
        start = d["decided_day"] + (1 if path == "offline_only" else 0)
        modes.update(_days(start, horizon, "full", 1.0))
    return Plan(candidate=cand, modes=modes, salt=cand)
