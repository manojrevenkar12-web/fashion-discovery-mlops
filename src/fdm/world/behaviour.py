"""
What customers really do with what they are shown. Clicks follow true taste, hype and position; a click becomes an
order only if the item is in stock in the customer's size at that moment; orders come back more often when the item's
fit disagrees with the customer's, when it was a weak match, or when it was an impulse buy of something viral.
All draws are keyed by (session, item, purpose), so every design faces the same customer luck.
"""
from __future__ import annotations

import numpy as np

from fdm.lib.keyed import tag, uniform

K_CLICK, K_BUY, K_RET, K_RETDAY, K_QUIT = tag("click"), tag("buy"), tag("return"), tag("return-day"), tag("quit")


def sigmoid(x: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-x))


def true_affinity(cust_style: np.ndarray, item_style: np.ndarray) -> np.ndarray:
    return np.einsum("sd,skd->sk", cust_style, item_style)


def clicks(seed: int, sid: np.ndarray, items: np.ndarray, aff: np.ndarray, hype: np.ndarray, appeal: np.ndarray, b: dict) -> np.ndarray:
    """items: (S, K) item ids or -1; returns (S, K) bool clicks."""
    pos = np.arange(items.shape[1])[None, :]
    p = sigmoid(b["click_affinity"] * aff + b["click_hype"] * hype + b["click_appeal"] * appeal + b["click_bias"]) \
        * np.exp(-b["position_decay"] * pos)
    u = uniform(seed ^ K_CLICK, sid[:, None], items)
    return (u < p) & (items >= 0)


def abandons(seed: int, sid: int, item: int, b: dict) -> bool:
    """After a failed bag add (the size shown as available has sold out), the customer may leave the session."""
    return bool(uniform(seed ^ K_QUIT, np.array([sid]), np.array([item]))[0] < b["abandon_after_failed_bag_add"])


def wants_to_buy(seed: int, sid: np.ndarray, items: np.ndarray, b: dict) -> np.ndarray:
    return uniform(seed ^ K_BUY, sid[:, None], items) < b["buy_given_click"]


def return_prob(fit_item: np.ndarray, fit_pref: np.ndarray, aff: np.ndarray, hype: np.ndarray, b: dict) -> np.ndarray:
    misfit = np.abs(fit_item - fit_pref) / 2
    return np.clip(b["return_base"] + b["return_misfit"] * misfit + b["return_low_affinity"] * (1 - aff) / 2
                   + b["return_hype"] * np.minimum(hype, 1.5), 0, 0.95)


def returned(seed: int, sid: np.ndarray, item: np.ndarray, p: np.ndarray, window: list) -> tuple[np.ndarray, np.ndarray]:
    ret = uniform(seed ^ K_RET, sid, item) < p
    lag = window[0] + uniform(seed ^ K_RETDAY, sid, item) * (window[1] - window[0])
    return ret, lag


def order_value(price: np.ndarray, ret: np.ndarray, econ: dict) -> np.ndarray:
    """Returns-adjusted contribution of an order: margin less fulfilment if kept, the cost of the round trip if returned."""
    return np.where(ret, -(econ["fulfil_cost"] + econ["return_cost"]), price * econ["margin_rate"] - econ["fulfil_cost"])
