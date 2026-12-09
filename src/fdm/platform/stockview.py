"""
The platform's view of stock: hourly snapshots of the stock stream, read through each partition's consumer lag. A
partition that falls behind shows sizes as available that sold out hours ago.
"""
from __future__ import annotations

import numpy as np


class StockView:
    def __init__(self):
        self.snaps: dict[int, np.ndarray] = {}

    def record(self, global_hour: int, stock: np.ndarray) -> None:
        self.snaps[global_hour] = stock.copy()
        for g in [g for g in self.snaps if g < global_hour - 60]:
            del self.snaps[g]

    def at(self, global_hour: int) -> np.ndarray:
        g = max([k for k in self.snaps if k <= global_hour], default=min(self.snaps))
        return self.snaps[g]

    def lagged(self, now_hour: float, lag_hours: np.ndarray, partition_of_item: np.ndarray) -> np.ndarray:
        """Stock as each item's partition consumer has applied it by `now_hour`."""
        out = self.at(int(np.floor(now_hour - lag_hours[0]))).copy()
        part = partition_of_item[: len(out)]
        for p in range(1, len(lag_hours)):
            m = part == p
            if m.any():
                out[m] = self.at(int(np.floor(now_hour - lag_hours[p])))[m]
        return out
