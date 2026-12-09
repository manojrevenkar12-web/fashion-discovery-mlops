# 0002: Release ranking models through a ladder judged on value after returns

## Context
In fashion, a model can sell more and keep less: orders rise while returns, which arrive one to two weeks later, rise faster. A two-week conversion A/B test ships such a model and exposes half of customers to any bad one. Offline metrics on logged data favour the production model and cannot see serving bugs.

## Decision
Every candidate climbs the same ladder: an offline floor (position-debiased NDCG on last week's logs), a shadow stage that recomputes serving features with the training pipeline (training-serving skew), team-draft interleaving, and a canary on 25% of customers judged on value per session after predicted returns, with bag adds as a second guardrail. Realised returns confirm the decision later. `fdm release` runs it; the model-release workflow fails when a stage stops a model.

## Consequences
In the study the ladder decides all three candidates correctly and shows no customer a bad model; the conversion A/B ships the trend chaser and the offline-only path ships the serving bug. The better model ships about a week later than offline-only would have shipped it; that is the price of checking. The return-risk model's calibration now matters, and needs its own monitoring.
