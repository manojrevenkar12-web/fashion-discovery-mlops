"""
What the platform has seen: interactions per item and customer, orders, returns that have come back, and spend. The
features and the embeddings are built only from this, never from the world's truth.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Observed:
    n_items: int
    n_customers: int
    days: int
    history: int = 7
    clicks_by_day: np.ndarray = None       # (days, n_items)
    orders_by_day: np.ndarray = None
    item_inter: np.ndarray = None          # cumulative interactions per item (clicks)
    cust_inter: np.ndarray = None
    cust_spend: np.ndarray = None
    cust_orders: np.ndarray = None
    returns_seen: np.ndarray = None        # returns that have arrived, per item
    orders_old: np.ndarray = None          # orders old enough for their return to have arrived, per item
    pending: list = field(default_factory=list)   # (arrive_day, item, returned)

    def __post_init__(self):
        self.clicks_by_day = np.zeros((self.history + self.days + 1, self.n_items), np.float32)
        self.orders_by_day = np.zeros((self.history + self.days + 1, self.n_items), np.float32)
        self.item_inter = np.zeros(self.n_items, np.float32)
        self.cust_inter = np.zeros(self.n_customers, np.float32)
        self.cust_spend = np.zeros(self.n_customers, np.float32)
        self.cust_orders = np.zeros(self.n_customers, np.float32)
        self.returns_seen = np.zeros(self.n_items, np.float32)
        self.orders_old = np.zeros(self.n_items, np.float32)

    def snapshot_counts(self, day: int) -> dict:
        d = day + self.history
        return {"orders_7d": self.orders_by_day[d - 7:d].sum(0), "clicks_2d": self.clicks_by_day[d - 2:d].sum(0),
                "clicks_7d": self.clicks_by_day[d - 7:d].sum(0), "item_inter": self.item_inter.copy(),
                "ret_rate": (self.returns_seen + 0.6) / (self.orders_old + 3.0)}

    def add_clicks(self, day: int, items: np.ndarray, customers: np.ndarray) -> None:
        np.add.at(self.clicks_by_day[day + self.history], items, 1)
        np.add.at(self.item_inter, items, 1)
        np.add.at(self.cust_inter, customers, 1)

    def add_orders(self, day: int, items: np.ndarray, customers: np.ndarray, prices: np.ndarray) -> None:
        np.add.at(self.orders_by_day[day + self.history], items, 1)
        np.add.at(self.cust_spend, customers, prices)
        np.add.at(self.cust_orders, customers, 1)

    def settle_returns(self, day: float) -> None:
        keep = []
        for arr, item, ret in self.pending:
            if arr <= day:
                self.orders_old[item] += 1
                self.returns_seen[item] += ret
            else:
                keep.append((arr, item, ret))
        self.pending = keep
