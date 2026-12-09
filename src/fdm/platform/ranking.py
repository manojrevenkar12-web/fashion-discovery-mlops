"""
Ranking: features from what the platform has observed, standardised with the training statistics, scored by a linear
model per version. A serving bug (prices in pence where training used pounds) is a version property, as such bugs are.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

FEATURES = ["affinity", "popularity", "trend", "newness", "price_fit", "return_risk"]


@dataclass
class Model:
    name: str
    weights: np.ndarray
    serving_bug: str | None = None


def models(cfg: dict) -> dict[str, Model]:
    return {k: Model(k, np.array(v["weights"], np.float32), v.get("serving_bug")) for k, v in cfg["models"].items()}


def raw_features(aff: np.ndarray, cand: np.ndarray, ctx: dict, now_day: float, price_scale: float = 1.0) -> np.ndarray:
    """aff, cand: (S, R); ctx holds per-item observed arrays and per-session typical price. Returns (S, R, F)."""
    c = np.maximum(cand, 0)
    pop = np.log1p(ctx["orders_7d"][c])
    trend = np.log((ctx["clicks_2d"][c] / 2 + 1) / (ctx["clicks_7d"][c] / 7 + 1))
    new = (now_day - ctx["arrive_seen"][c] < 7).astype(np.float32)
    price_fit = -np.abs(np.log(ctx["price"][c] * price_scale) - np.log(ctx["typical_price"])[:, None])
    risk = ctx["ret_rate"][c] + 0.2 * (1 - aff)
    return np.stack([aff, pop, trend, new, price_fit, risk], axis=-1).astype(np.float32)


def score(raw: np.ndarray, m: Model, norm: dict) -> np.ndarray:
    z = (raw - norm["mean"]) / norm["std"]
    return z @ m.weights


def psi(train: np.ndarray, serve: np.ndarray, bins: int = 10) -> float:
    """Population stability index of one feature, serving against training, on training deciles."""
    qs = np.unique(np.quantile(train, np.linspace(0, 1, bins + 1)))
    if len(qs) < 3:
        return 0.0
    a = np.histogram(np.clip(train, qs[0], qs[-1]), qs)[0] / len(train) + 1e-4
    b = np.histogram(np.clip(serve, qs[0], qs[-1]), qs)[0] / max(1, len(serve)) + 1e-4
    return float(np.sum((b - a) * np.log(b / a)))


def ndcg_at(scores: np.ndarray, clicks: np.ndarray, valid: np.ndarray, k: int = 10, bias: float = 0.0) -> float:
    """Mean NDCG@k of clicked items when each logged slate is re-ranked by `scores` (S, K). With `bias`, each click is
    weighted by the inverse of its logged slot's click propensity, so the production model's own ordering is not rewarded."""
    k = min(k, scores.shape[1])
    s = np.where(valid, scores, -np.inf)
    order = np.argsort(-s, axis=1)[:, :k]
    w = clicks.astype(float) * np.exp(bias * np.arange(clicks.shape[1]))[None, :]
    clicks = w
    gains = np.take_along_axis(clicks, order, 1)
    disc = 1 / np.log2(np.arange(2, k + 2))
    dcg = (gains * disc).sum(1)
    ideal = (-np.sort(-clicks.astype(float), 1)[:, :k] * disc).sum(1)
    m = ideal > 0
    return float((dcg[m] / ideal[m]).mean()) if m.any() else 0.0
