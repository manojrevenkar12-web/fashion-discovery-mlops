"""
The stock event stream: bag reservations, orders and warehouse adjustments, partitioned by a key, each partition read
by one consumer with fixed throughput. A hot key (one brand's limited drop) can push one partition past its consumer,
and its backlog becomes stock the platform has not seen yet.
"""
from __future__ import annotations

import numpy as np

from fdm.lib.keyed import tag, uniform


def partition_of(n_items: int, brand: np.ndarray, key: str, partitions: int) -> np.ndarray:
    if key == "brand":
        return (brand * 2654435761 % 2**32 % partitions).astype(np.int32)
    return (uniform(tag("partition"), np.arange(n_items)) * partitions).astype(np.int32)


class Hub:
    def __init__(self, cfg: dict, part: np.ndarray):
        self.cfg, self.part = cfg, part
        self.P = cfg["partitions"]
        self.backlog = np.zeros(self.P)
        self.lag_hours = np.full(self.P, 0.0)
        self.stalled = np.zeros(self.P, bool)

    def hour(self, bag_items: np.ndarray, order_items: np.ndarray, background_factor: float = 1.0) -> np.ndarray:
        """Feed one hour of events; returns each partition's consumer lag (hours) at the end of the hour."""
        c = self.cfg
        ev = np.bincount(self.part[bag_items], minlength=self.P) * c["events_per_bag_add"]
        ev = ev + np.bincount(self.part[order_items], minlength=self.P) * c["events_per_order"]
        ev = ev + c["background_per_hour"] * background_factor / self.P
        cap = c["consumer_capacity_per_partition_per_hour"]
        drained = np.where(self.stalled, 0.0, cap)
        self.backlog = np.maximum(0.0, self.backlog + ev - drained)
        # an idle consumer applies events within minutes; a backlog takes backlog/capacity hours to drain
        self.stall_hours = getattr(self, "stall_hours", np.zeros(self.P)) * self.stalled + self.stalled
        self.lag_hours = c.get("base_lag_minutes", 2) / 60 + np.where(self.stalled, self.stall_hours, self.backlog / cap)
        self.last_events = ev
        return self.lag_hours
