"""
Files other parts of the repo read, written from the study: the Go gateway's parity fixtures (a slice of the dev
catalogue on one day plus requests with the reference answers) and the dashboard's data.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from fdm.platform.serve_ref import recommend


def snapshot(w, cap: dict, n_items: int = 2000, model: str = "prod_v1") -> dict:
    ids, E, stock, ctx = cap["ids"], cap["E"], cap["stock"], cap["ctx"]
    take = np.sort(np.argsort(-ctx["orders_7d"][ids])[:n_items])        # the best-selling slice, so stock filters bite
    items = []
    for j in take:
        i = int(ids[j])
        items.append({"id": i, "emb": [round(float(x), 6) for x in E[j]], "category": int(w.cat.category[i]),
                      "price": float(w.cat.price[i]), "arrive": round(float(w.cat.arrive_day[i]), 4),
                      "orders_7d": float(ctx["orders_7d"][i]), "clicks_2d": float(ctx["clicks_2d"][i]),
                      "clicks_7d": float(ctx["clicks_7d"][i]), "ret_rate": round(float(ctx["ret_rate"][i]), 6),
                      "stock": [int(x) for x in stock[i]]})
    m = w.pcfg["models"][model]
    return {"day": cap["day"], "items": items, "mean": [float(x) for x in w.norm["mean"]], "std": [float(x) for x in w.norm["std"]],
            "model": {"name": model, "weights": m["weights"], **({"serving_bug": m["serving_bug"]} if m.get("serving_bug") else {})},
            "retrieval_candidates": w.pcfg["retrieval_candidates"], "anchor_weight": w.cfg["anchor_weight"],
            "slots_carousel": w.cfg["slots"]["carousel"], "slots_search": w.cfg["slots"]["search"]}


def parity_fixtures(w, cap: dict, root: Path, n_requests: int = 120) -> None:
    out = root / "gateway" / "testdata"
    out.mkdir(parents=True, exist_ok=True)
    for model in ("prod_v1", "cand_skew"):
        snap = snapshot(w, cap, model=model)
        s = cap["sessions"]
        live = {it["id"] for it in snap["items"]}
        reqs = []
        for k in range(0, len(s.sid), max(1, len(s.sid) // n_requests))[:n_requests]:
            c = int(s.customer[k])
            anchor = int(s.anchor[k]) if int(s.anchor[k]) in live else -1
            req = {"user": [round(float(x), 6) for x in cap["U"][k]], "anchor": anchor, "size": int(w.cust.size[c]),
                   "category": int(s.query_cat[k]), "typical_price": round(float(cap["ctx"]["typical_price"][k]), 4),
                   "now": round(cap["day"] + float(s.hour[k]) / 24, 4)}
            reqs.append({"request": req, "expected": recommend(snap, req)["items"]})
        name = "snapshot" if model == "prod_v1" else f"snapshot_{model}"
        (out / f"{name}.json").write_text(json.dumps(snap, separators=(",", ":")) + "\n")
        (out / f"requests_{model}.json").write_text(json.dumps(reqs, separators=(",", ":")) + "\n")


def dashboard(res: dict, root: Path) -> None:
    out = root / "dashboard" / "public" / "data"
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, sort_keys=True) + "\n")
