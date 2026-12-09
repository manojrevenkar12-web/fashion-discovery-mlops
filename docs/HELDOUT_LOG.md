# Held-out log

The held-out world (seed 4141: different catalogue, customers, sessions and luck) runs once, after the claims in `configs/claims.yml` are committed. This file records what happened.

## 9 December 2026: the one run

- Claims committed at `96f76cb`; `fdm heldout` ran once; lock in `results/heldout.lock`. Results are from that commit and were not regenerated.
- **21 of 24 claims held.** All seven freshness claims held (sold-out sizes shown: 20.7% nightly, 0% streaming; streaming +£16.7 per 1,000 sessions after returns over a nightly index, interval +8.5 to +24.8). All four peak-capacity claims and the three incident-alerting claims held. The ladder again decided all three candidates correctly, stopped the trend chaser and the serving bug, and beat a conversion A/B by £80 and offline-only shipping by £116 per 1,000 sessions.

### The three that failed

1. **`better_model_ships` failed: the canary stopped the better model.** On held-out letters the better model is worth +£8.5 per 1,000 sessions if shipped to everyone, but the interval (−1.5 to +18.6) includes no gain, and the canary (25% of customers, five days) measured −0.4p per session after predicted returns with a lower bound of −4.7p, just past the −4p guardrail. The canary is not powered to confirm small gains: it was designed to stop large losses. The right fix is variance reduction (CUPED on each customer's pre-period) or a longer canary for candidates that pass every other stage; not done here.
2. **`ladder_exposes_no_customer_to_a_bad_model` failed on a definition.** "Should ship" means the full-exposure interval is above zero; for the better model it is not, so the 10,240 sessions that saw it in interleaving and the canary count as exposure to a model that should not ship. That model was not harmful (point estimate +8.5). No session saw the trend chaser or the serving bug through the ladder; offline-only shipping exposed 238,000 sessions and the conversion A/B 175,367.
3. **`brand_keyed_stream_lags_at_peak` failed: no hot key on this world.** On dev, keying stock events by brand lagged 25 minutes at peak; on held-out the busiest brand partition stayed within the consumers' capacity (4 minutes). Whether brand keying hurts depends on how concentrated demand is on a few brands; item keying is still the safe default, but the study does not show brand keying always fails.

### Worth saying

- The unalerted consumer crash again left stock stale for 39 hours as the backlog drained at peak (316 extra failed bag adds, 63 orders lost); with the freshness SLO it paged within the hour and caused none.
- Streaming's gain over nightly on the four peak days alone is not separable from zero on either world; the gain is a whole-window result.
