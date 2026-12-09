# 0001: Stream stock by size and new arrivals into serving

## Context
A fashion catalogue churns: about 6% new each week, and popular sizes sell out within days. A nightly index and nightly stock snapshot keep recommending sizes that have gone and hide today's arrivals until tomorrow.

## Decision
The gateway applies stock events (keyed by item) as they arrive and filters candidates on stock in the customer's own size; new arrivals are embedded from attributes and upserted within minutes, then picked up by the nightly retrain. Precomputed carousels remain, but only as the fallback when the model path is late or a customer is unknown.

## Consequences
In the study, sold-out sizes in recommendations fall from about a fifth of slots to none, failed bag adds almost disappear, and value per session after returns rises with a 95% interval above zero. A size-blind stock filter barely helps. The cost is a stock stream that serving now depends on, so it gets its own SLO (ADR 0003).
