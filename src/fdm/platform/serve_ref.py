"""
One request through the serving path, in plain Python: the reference the Go gateway is tested against
(gateway/serve/parity_test.go) and the same algorithm the study runs in batch (study/sim.py: _serve_hour).
"""
from __future__ import annotations

import math


def _features(it: dict, aff: float, req: dict, scale: float) -> list[float]:
    return [aff, math.log1p(it["orders_7d"]), math.log((it["clicks_2d"] / 2 + 1) / (it["clicks_7d"] / 7 + 1)),
            1.0 if req["now"] - it["arrive"] < 7 else 0.0,
            -abs(math.log(it["price"] * scale) - math.log(req["typical_price"])), it["ret_rate"] + 0.2 * (1 - aff)]


def recommend(snap: dict, req: dict) -> dict:
    items = snap["items"]
    pos = {it["id"]: i for i, it in enumerate(items)}
    u = [float(x) for x in req["user"]]
    if len(u) != len(items[0]["emb"]):
        return {"items": [], "path": "fallback"}
    anchor = req.get("anchor", -1)
    ai = pos.get(anchor) if anchor >= 0 else None
    if ai is not None:
        aw = snap["anchor_weight"]
        u = [(1 - aw) * u[d] + aw * float(items[ai]["emb"][d]) for d in range(len(u))]
        n = math.sqrt(sum(x * x for x in u))
        u = [x / n for x in u]
    cands = []
    for i, it in enumerate(items):
        if req["category"] >= 0 and it["category"] != req["category"]:
            continue
        if ai is not None and i == ai:
            continue
        if it["stock"][req["size"]] <= 0:
            continue
        a = 0.0
        for d, x in enumerate(it["emb"]):
            a += u[d] * float(x)
        cands.append((i, a))
    cands.sort(key=lambda t: (-t[1], t[0]))
    cands = cands[: snap["retrieval_candidates"]]
    m = snap["model"]
    scale = 100.0 if m.get("serving_bug") == "price_in_pence" else 1.0
    scored = []
    for i, a in cands:
        f = _features(items[i], a, req, scale)
        s = 0.0
        for j in range(len(f)):
            s += (f[j] - snap["mean"][j]) / snap["std"][j] * m["weights"][j]
        scored.append((i, s))
    scored.sort(key=lambda t: (-t[1], t[0]))
    k = snap["slots_search"] if req["category"] >= 0 else snap["slots_carousel"]
    top = scored[:k]
    return {"items": [items[i]["id"] for i, _ in top], "scores": [s for _, s in top], "path": "model", "model": m["name"]}
