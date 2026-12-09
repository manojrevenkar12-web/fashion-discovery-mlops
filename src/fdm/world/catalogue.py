"""
The catalogue as it really is: items with a true style vector, a fit bias (runs small or large), a price, a brand, a
category, stock by size, and hype that rises and fades. Items arrive every day and sizes sell out. The platform never
reads this module directly; it sees events (arrivals, stock changes) and interactions.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fdm.lib.keyed import rng


@dataclass
class Catalogue:
    style: np.ndarray        # (n, dim) true style, unit vectors
    category: np.ndarray     # (n,) int
    brand: np.ndarray        # (n,) int
    price: np.ndarray        # (n,) GBP
    fit: np.ndarray          # (n,) -1 runs small, 0 true, +1 runs large
    popularity: np.ndarray   # (n,) prior appeal
    arrive_day: np.ndarray   # (n,) day the item went live (negative = before the window)
    viral_day: np.ndarray    # (n,) day its hype peaks, -999 if never
    stock: np.ndarray        # (n, sizes) live units, mutated by the simulation
    hype_peak: np.ndarray    # (n,) peak hype for viral items

    @property
    def n(self) -> int:
        return len(self.price)

    def live(self, day: float) -> np.ndarray:
        return self.arrive_day <= day

    def hype(self, day: float, cfg: dict) -> np.ndarray:
        h = cfg["hype"]
        d = np.abs(day - self.viral_day)
        out = np.where(self.viral_day > -900, self.hype_peak * 0.5 ** (d / h["half_life_days"]), 0.0)
        if int(day) in cfg["peak"]["days"]:
            out = out * cfg["peak"]["hype_boost"]
        return out


def _unit(x: np.ndarray) -> np.ndarray:
    return x / np.linalg.norm(x, axis=1, keepdims=True)


def build(seed: int, cfg: dict) -> Catalogue:
    r = rng(seed, "catalogue")
    dim, ncat, nbrand = cfg["dim"], len(cfg["categories"]), cfg["brands"]
    n = cfg["items_initial"] + cfg["arrivals_per_day"] * cfg["days"]
    cat_centre = _unit(r.normal(size=(ncat, dim)))
    brand_centre = _unit(r.normal(size=(nbrand, dim)))
    category = r.integers(0, ncat, n)
    brand = r.integers(0, nbrand, n)
    style = _unit(0.9 * cat_centre[category] + 0.7 * brand_centre[brand] + 0.8 * r.normal(size=(n, dim)))
    brand_price = np.exp(r.normal(3.1, 0.45, nbrand))
    price = np.round(np.clip(brand_price[brand] * np.exp(r.normal(0, 0.25, n)), 6, 180), 2)
    fit = r.choice([-1, 0, 1], size=n, p=[0.18, 0.66, 0.16])
    popularity = r.lognormal(0, 0.6, n)
    arrive = np.full(n, -60.0)
    k0 = cfg["items_initial"]
    arrive[:k0] = -r.uniform(1, 120, k0)
    for d in range(cfg["days"]):
        lo = k0 + d * cfg["arrivals_per_day"]
        arrive[lo:lo + cfg["arrivals_per_day"]] = d + r.uniform(0.25, 0.75, cfg["arrivals_per_day"])   # arrive in office hours
    viral = np.where(r.uniform(size=n) < cfg["hype"]["share_viral"], np.maximum(arrive, 0) + r.uniform(0, cfg["days"], n), -999.0)
    lam = cfg["stock_mean_per_size"] * np.clip(popularity, 0.4, 3.0)
    dr = cfg.get("drop")
    if dr:
        j = np.arange(n - dr["items"], n)          # the drop replaces the last arrivals of the window
        brand[j] = dr["brand"]
        style[j] = _unit(0.9 * cat_centre[category[j]] + 0.7 * brand_centre[dr["brand"]] + 0.8 * r.normal(size=(len(j), dim)))
        price[j] = np.round(brand_price[dr["brand"]] * np.exp(r.normal(0, 0.15, len(j))), 2)
        arrive[j] = dr["day"] + dr["hour"] / 24
        viral[j] = arrive[j]
        lam[j] = dr["stock_mean_per_size"]
    stock = r.poisson(lam[:, None], size=(n, cfg["sizes"])).astype(np.int32)
    size_curve = np.array([0.5, 0.9, 1.2, 1.2, 0.9, 0.5])[: cfg["sizes"]]
    stock = np.round(stock * size_curve).astype(np.int32)
    peak = np.full(n, cfg["hype"]["peak"])
    if dr:
        peak[j] = dr["hype"]
    return Catalogue(style, category, brand, price, fit, popularity, arrive, viral, stock, peak)
