"""Customers as they really are: a true style, a size, a fit preference, a price comfort, and how often they shop."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fdm.lib.keyed import rng


@dataclass
class Customers:
    style: np.ndarray       # (m, dim)
    size: np.ndarray        # (m,) 0..sizes-1
    fit_pref: np.ndarray    # (m,) -1 likes snug, 0, +1 likes loose; disagreement with an item's fit drives returns
    price_comfort: np.ndarray
    activity: np.ndarray    # relative visit rate
    fav_category: np.ndarray

    @property
    def n(self) -> int:
        return len(self.size)


def build(seed: int, cfg: dict, cat_style: np.ndarray, cat_of_item: np.ndarray) -> Customers:
    r = rng(seed, "customers")
    m, dim, ncat = cfg["customers"], cfg["dim"], len(cfg["categories"])
    fav = r.integers(0, ncat, m)
    # each customer's taste sits near the items of a favourite category, plus a personal twist
    centres = np.stack([cat_style[cat_of_item == c].mean(axis=0) for c in range(ncat)])
    style = centres[fav] + 0.9 * r.normal(size=(m, dim)) / np.sqrt(dim) * 2.2
    style = style / np.linalg.norm(style, axis=1, keepdims=True)
    size = r.choice(cfg["sizes"], size=m, p=np.array([0.08, 0.2, 0.27, 0.25, 0.14, 0.06])[: cfg["sizes"]] / 1.0)
    fit_pref = r.choice([-1, 0, 1], size=m, p=[0.2, 0.6, 0.2])
    price_comfort = np.exp(r.normal(3.2, 0.5, m))
    activity = r.lognormal(0, 1.0, m)
    return Customers(style, size, fit_pref, price_comfort, activity, fav)
