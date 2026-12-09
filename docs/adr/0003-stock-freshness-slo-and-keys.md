# 0003: Stock freshness is an SLO, and stock events are keyed by item

## Context
When the stock stream falls behind, serving shows sizes that sold out hours ago. Nothing errors, so latency and error-rate alerts stay quiet. Keying events by brand puts one brand's peak (a limited drop) on one consumer.

## Decision
Stock freshness is an SLO (99% of stock events applied within five minutes) with multi-window burn-rate alerts. The runbook's first step is mitigation: the gateway checks stock at serve time for lagging partitions (about 7 ms more). Events are keyed by item id, and consumer throughput is sized for the peak hour of the busiest partition.

## Consequences
In the study a consumer crash during a peak-day drop is paged within the hour and causes no extra failed bag adds; unalerted, the view is stale for well over half a day as the backlog drains at peak. Keyed by brand, the same peak lags tens of minutes with no incident at all.
