"""Who visits when, and what they ask for. Sessions exist independently of the platform, so every design serves the
same visits. A limited drop (one brand releasing a hyped collection at noon on a peak day) is part of the world."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fdm.lib.keyed import rng


@dataclass
class Sessions:
    sid: np.ndarray        # global session id
    customer: np.ndarray
    hour: np.ndarray       # fractional hour of day
    search: np.ndarray     # bool: a search query (category) vs a carousel request
    query_cat: np.ndarray  # category searched, -1 for carousel
    anchor: np.ndarray     # product page a carousel sits on, -1 for search


def for_day(seed: int, day: int, cfg: dict, activity: np.ndarray, fav: np.ndarray, item_cat: np.ndarray | None = None,
            item_live: np.ndarray | None = None, item_pop: np.ndarray | None = None) -> Sessions:
    r = rng(seed, "sessions", day)
    n = int(cfg["sessions_per_day"] * (cfg["peak"]["traffic_factor"] if day in cfg["peak"]["days"] else 1.0))
    cust = r.choice(len(activity), size=n, p=activity / activity.sum())
    hp = np.array(cfg["hours"], float)
    hour = r.choice(24, size=n, p=hp / hp.sum()) + r.uniform(0, 1, n)
    order = np.argsort(hour, kind="stable")
    cust, hour = cust[order], hour[order]
    search = r.uniform(size=n) < cfg["search_share"]
    ncat = len(cfg["categories"])
    qcat = np.where(search, np.where(r.uniform(size=n) < 0.7, fav[cust], r.integers(0, ncat, n)), -1)
    sid = day * 1_000_000 + np.arange(n)
    anchor = np.full(n, -1, np.int64)
    if item_cat is not None:
        # a carousel sits on a product page, mostly in the customer's favourite category, weighted by appeal
        want = np.where(r.uniform(size=n) < 0.7, fav[cust], r.integers(0, ncat, n))
        for c in range(ncat):
            pool = np.where(item_live & (item_cat == c))[0]
            m = (~search) & (want == c)
            if len(pool) and m.any():
                p = item_pop[pool] / item_pop[pool].sum()
                anchor[m] = r.choice(pool, size=int(m.sum()), p=p)
    return Sessions(sid, cust, hour, search, qcat, anchor)
