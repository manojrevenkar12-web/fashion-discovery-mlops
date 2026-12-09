"""
The two-tower model, simulated. A real system learns item and customer vectors from interactions; here the learned
vector is the true one plus noise that shrinks as the platform observes more interactions, and an item that has just
arrived is embedded from its attributes alone (much noisier). This is the only platform module that touches truth,
and only to synthesise what a trained model would output; decisions never read truth.
"""
from __future__ import annotations

import numpy as np

from fdm.lib.keyed import normal, tag

K_ITEM, K_COLD, K_USER = tag("item-emb"), tag("cold-emb"), tag("user-emb")


def _noisy(base: np.ndarray, sigma: np.ndarray, key: int, ids: np.ndarray, build: int) -> np.ndarray:
    d = base.shape[1]
    z = normal(key, ids[:, None], np.full((1, d), build), np.arange(d)[None, :]).astype(np.float32)
    v = base + sigma[:, None] * z / np.sqrt(d)
    return (v / np.linalg.norm(v, axis=1, keepdims=True)).astype(np.float32)


def items_learned(true_style: np.ndarray, ids: np.ndarray, inter: np.ndarray, cfg: dict, seed: int, build_day: int) -> np.ndarray:
    sigma = cfg["item_noise_learned"] / np.sqrt(1 + inter[ids] / cfg["item_interactions_half"]) + 0.0
    return _noisy(true_style[ids], sigma.astype(np.float32), seed ^ K_ITEM, ids, build_day)


def items_cold(true_style: np.ndarray, ids: np.ndarray, cfg: dict, seed: int) -> np.ndarray:
    return _noisy(true_style[ids], np.full(len(ids), cfg["item_noise_cold"], np.float32), seed ^ K_COLD, ids, 0)


def users(true_style: np.ndarray, ids: np.ndarray, inter: np.ndarray, cfg: dict, seed: int, build_day: int) -> np.ndarray:
    seen = inter[ids]
    sigma = np.where(seen > 0, cfg["user_noise_learned"] / np.sqrt(1 + seen / cfg["user_interactions_half"]), cfg["user_noise_cold"])
    return _noisy(true_style[ids], sigma.astype(np.float32), seed ^ K_USER, ids, build_day)
