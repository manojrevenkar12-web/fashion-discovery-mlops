"""
The checks a ranking model passes on its way to customers, each answering one question with the evidence available at
that stage:

  offline      does it rank last week's clicked items higher? (logged slates, training features)
  shadow       does it see the same features in serving as in training? (population stability, per feature)
  interleave   do customers prefer its picks, shown side by side? (team-draft credit, sign test)
  canary       does it earn more after predicted returns, and keep bag adds? (10% of customers vs the rest)

Returns take one to two weeks to come back, so the canary judges value on predicted returns and the realised returns
confirm it later. A conversion-only A/B test can ship a model that sells more and keeps less.
"""
from __future__ import annotations

import math

import numpy as np

from fdm.platform.ranking import FEATURES, Model, ndcg_at, score


def offline(logs: dict, cand: Model, prod: Model, norm: dict, bias: float) -> dict:
    raw = np.concatenate(logs["raw"])
    clk, valid = np.concatenate(logs["clicks"]), np.concatenate(logs["valid"])
    a = ndcg_at(score(raw, prod, norm), clk, valid, bias=bias)
    b = ndcg_at(score(raw, cand, norm), clk, valid, bias=bias)
    return {"ndcg_prod": round(a, 4), "ndcg_cand": round(b, 4), "gain": round(b / a - 1, 4), "slates": int(len(raw))}


def shadow(pairs: list, skew_max: float) -> dict:
    """Training-serving skew: the candidate's serving features logged in shadow, recomputed by the training pipeline for
    the same requests and items; the share of values that disagree, per feature."""
    serve = np.concatenate([p[0] for p in pairs])
    train = np.concatenate([p[1] for p in pairs])
    mism = {f: round(float((np.abs(serve[:, i] - train[:, i]) > 1e-4 * (1 + np.abs(train[:, i]))).mean()), 4) for i, f in enumerate(FEATURES)}
    worst = max(mism, key=mism.get)
    return {"mismatch": mism, "worst": worst, "pairs": int(len(serve)), "pass": mism[worst] <= skew_max}


def interleave(rec: dict, days: tuple[int, int]) -> dict:
    m = (rec["arm"] == 2) & (rec["day"] >= days[0]) & (rec["day"] < days[1])
    a, b = rec["credit_a"][m], rec["credit_b"][m]
    wins_b, wins_a = int((b > a).sum()), int((a > b).sum())
    n = wins_a + wins_b
    z = (wins_b - wins_a) / math.sqrt(n) if n else 0.0
    return {"sessions": int(m.sum()), "cand_wins": wins_b, "prod_wins": wins_a,
            "cand_preference": round(wins_b / n, 4) if n else 0.5, "z": round(z, 2), "pass": z > -1.645}


def _diff(x: np.ndarray, y: np.ndarray, z: float = 1.645) -> tuple[float, float, float]:
    d = x.mean() - y.mean()
    se = math.sqrt(x.var(ddof=1) / len(x) + y.var(ddof=1) / len(y))
    return float(d), float(d - z * se), float(d + z * se)


def canary(rec: dict, days: tuple[int, int], g: dict) -> dict:
    inwin = (rec["day"] >= days[0]) & (rec["day"] < days[1])
    c, t = inwin & (rec["arm"] == 0), inwin & (rec["arm"] == 1)
    est = _diff(rec["est_net"][t], rec["est_net"][c])
    bag = _diff(rec["bag_add"][t], rec["bag_add"][c])
    base_bag = rec["bag_add"][c].mean()
    conv = _diff(rec["orders"][t], rec["orders"][c])
    ok_net = est[1] >= g["est_net_per_session"]
    ok_bag = bag[1] / base_bag >= g["bag_add_rate"]
    return {"sessions_canary": int(t.sum()), "est_net_diff": [round(v, 4) for v in est],
            "bag_add_rel_lo": round(bag[1] / base_bag, 4), "orders_diff": [round(v, 4) for v in conv],
            "pass": bool(ok_net and ok_bag), "failed": [k for k, ok in (("est_net", ok_net), ("bag_add", ok_bag)) if not ok]}


def ab_conversion(rec: dict, days: tuple[int, int], alpha: float) -> dict:
    inwin = (rec["day"] >= days[0]) & (rec["day"] < days[1])
    c, t = inwin & (rec["arm"] == 0), inwin & (rec["arm"] == 1)
    d, lo, hi = _diff(rec["orders"][t], rec["orders"][c], z=1.96 if alpha == 0.05 else 1.645)
    return {"orders_diff": [round(d, 5), round(lo, 5), round(hi, 5)], "sessions": int(inwin.sum()), "ship": lo > 0}
