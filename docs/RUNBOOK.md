# Runbook: discovery gateway

## latency
p99 above 120 ms is burning the error budget.
1. Check `discovery_fallbacks_total`: if fallbacks are rising, the model path is late; the shop is still served.
2. Check replica count against the KEDA floor and CPU. If pods are pending, the serving node pool is at its ceiling: raise `serving_max_nodes` or shed to the precomputed carousel (`deadline` lower).
3. If a new model version rolled out in the last hour, roll it back (`helm rollback`), then run its ladder again.

## stock-stale
Stock events are more than 5 minutes behind. Customers are being shown sizes that sold out, and bag adds will fail.
1. Mitigate first: the gateway checks stock synchronously for the lagging partitions (adds about 7 ms). In the study this stops failed bag adds within the hour.
2. Find the cause: consumer crash-looping (a malformed event: dead-letter it and restart), or one partition hot (a key that concentrates load: events must be keyed by item, not brand).
3. Watch the backlog drain; at peak, a long stall takes hours to drain at normal consumer throughput, so scale consumers out until lag is under the SLO.
4. Write up: start, detection, mitigation, cause, and the freshness budget used.

## fallbacks
More than 5% of requests get the precomputed carousel. Usually a symptom of the latency or stock pages; if neither is firing, check the feature store for missing customer embeddings (unknown customers fall back to best sellers).
