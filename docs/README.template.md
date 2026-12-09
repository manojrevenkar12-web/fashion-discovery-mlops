# fashion-discovery-mlops

**The ML platform behind fashion search and recommendations, built for the problems a fashion catalogue actually has: thousands of new items a week, sizes that sell out by the hour, many orders coming back, and a Black Friday weekend that triples traffic.** A Go serving gateway with a size-aware stock filter and fallbacks; a streaming index that shows new arrivals within minutes; a release ladder that stops models which sell more but keep less after returns; a capacity plan for the peak; SLOs, alerts and a runbook for the stock stream; Terraform for AKS, Helm, and CI/CD that runs it all.

Built as a portfolio project for the ASOS *Senior Machine Learning Engineer (MLOps), Search & Recommendations* role. The retailer, its customers and the two-tower model are **simulated** with known truth (see [Limits](#limits)); the serving code, the infrastructure and the release tooling are real. No ASOS data, name in code, or brand asset is used.

## Results ({{split}} world, run once)

| | Nightly index (status quo shape) | **This repo** |
|---|---:|---:|
| Recommendation slots showing a size that has already sold out | {{oos_n}} | **{{oos_s}}** |
| Failed bag adds per 1,000 sessions (customer picks a size that is gone) | {{fail_n}} | **{{fail_s}}** |
| £ per 1,000 sessions after returns | {{net_n}} | **{{net_s}}** ({{gain_n}}, 95% CI {{gain_n_ci}}) |
| Impressions per new arrival on its first day | {{new_n}} | **{{new_s}}** |
| Ranking candidates decided correctly (of 3) | {{right_off}} shipping on offline metrics, {{right_ab}} with a conversion A/B | **{{right_platform}}** with the release ladder |
| Sessions shown a model that should not have shipped | {{exp_off}} / {{exp_ab}} | **{{exp_pl}}** |
| Minutes over the 120 ms p99 SLO through the peak | {{hpa_min}} with CPU autoscaling alone | **{{shed_min}}** |
| Stock stream stale after a consumer crash during a drop | {{na_hours}} hours without an alert | **page in {{sa_detect}} h, {{sa_fail}} extra failed bag adds** |

{{sessions}} sessions over {{days}} days from {{customers}} customers; {{items_start}} items at the start and {{new_items}} new arrivals. {{claims_line}} (lock: `{{lock}}`).

![Value per 1,000 sessions by day and design](docs/charts/designs.svg)

### What the numbers say

1. **Freshness is worth more than a better model.** Keeping the index and stock current, in the customer's size, earns {{gain_n_rel}} more per session after returns than a nightly index and {{gain_p_rel}} more than nightly batch carousels. A stock filter that ignores size barely helps: whole items rarely sell out; a customer's size does.
2. **Conversion is the wrong release metric for fashion.** The candidate that chases popular, hot items lifts orders by {{trend_orders}} per 1,000 sessions in a two-week A/B test, so a conversion test ships it; after returns it loses {{trend_truth}} £ per 1,000 sessions. The ladder's canary, judged on value after *predicted* returns (real returns arrive one to two weeks later), stops it.
3. **Serving bugs need a serving check.** A genuinely better model with prices read in pence at serving passes offline evaluation and interleaving; it would have cost {{skew_truth}} £ per 1,000 sessions. The shadow stage recomputes serving features with the training pipeline and stops it before any customer sees it.
4. **The peak is planned, not absorbed.** App push campaigns double traffic within a minute; CPU autoscaling alone spends {{hpa_min}} minutes over the latency SLO and fails {{hpa_fail}} requests. Scheduled floors for known spikes plus shedding overflow to precomputed carousels take that to {{shed_min}} for {{shed_cost}} over the eight days, against {{peak_cost}} for a fleet sized for the peak all week.
5. **Stock freshness needs an SLO of its own.** A malformed event in a new collection's feed stops the stock consumer at noon on a peak day. Without an alert the stream is stale for {{na_hours}} hours (lag up to {{na_lag_h}} h, as the backlog drains at peak), causing {{na_fail}} extra failed bag adds and {{na_orders}} lost orders, and using {{na_budget}}× the month's freshness error budget. With the freshness SLO the page goes out within {{sa_detect}} h and the runbook's serve-time stock check stops the damage.

### Catalogue freshness: every design, same customers and same luck

{{design_table}}

### Model releases

![Release outcomes](docs/charts/releases.svg)

{{release_tables}}

Offline: NDCG@10 on last week's logged slates with clicks re-weighted by position propensity, a floor rather than a gate, because logs favour the model that produced them. Shadow: the candidate's serving features logged for live requests and recomputed by the training pipeline; any feature that disagrees on more than 1% of values stops it. Interleaving: team-draft, 10% of customers, two days. Canary: 25% of customers for five days; value per session after predicted returns may not fall by more than £0.04 at 90% confidence, and bag adds may not fall by more than 15%.

### Peak capacity

![Latency through the peak](docs/charts/capacity.svg)

{{capacity_table}}

Service time per request comes from the Go gateway's load test: {{lt_small}} ms of CPU at the study's catalogue size and {{lt_full}} ms at 85,000 items ({{service_ms}} ms used here). Traffic ({{peak_rps}} requests a second at the worst minute), pod and node start times, and the vCPU price are assumptions, stated in `configs/platform.yml`.

### Stock stream incident

![Stock lag during the incident](docs/charts/incident.svg)

Keyed by brand instead of item, the same peak with no incident lags up to {{brand_lag}} minutes ({{brand_hours}} hours over the SLO) because one brand's peak lands on one consumer; keyed by item it peaks at {{item_lag}} minutes.

### Dashboard

`cd dashboard && npm ci && npm run dev` opens the same numbers in four views.

| Catalogue freshness | Model releases |
|---|---|
| ![Freshness view](docs/screens/freshness.png) | ![Releases view](docs/screens/releases.png) |
| **Peak and incidents** | **Serving** |
| ![Peak view](docs/screens/peak.png) | ![Serving view](docs/screens/serving.png) |

## How it works

```mermaid
flowchart LR
  subgraph Nightly
    T[Two-tower retrain] --> S[Snapshot: embeddings, features, model] --> B[(Blob)]
    T --> P[Precomputed carousels] --> C[(Cosmos DB)]
  end
  subgraph Live
    E[Stock events, keyed by item] --> H[(Event Hubs)] --> G
    N[New arrivals, embedded from attributes] --> G
    B --> G[Go gateway on AKS]
    R[Request: customer, page, size, query] --> G
    G -->|late or unknown| C
    G --> M[/metrics/] --> A[Prometheus SLO burn-rate alerts]
  end
  subgraph Release
    L[Candidate] --> O[Offline] --> SH[Shadow skew] --> I[Interleaving] --> CA[Returns-aware canary] --> SHIP[Ship]
  end
```

- `src/fdm/world/`: the simulated retailer: catalogue with churn, hype and a limited drop; stock by size; customers with size and fit preferences; clicks, purchases, abandonment and returns.
- `src/fdm/platform/`: what the platform observes, the (simulated) two-tower model, the stock view through consumer lag, ranking features and models, and `serve_ref.py`, the reference serving path.
- `gateway/`: the Go serving gateway (retrieval, size-aware stock filter, ranking, fallbacks, stock and upsert endpoints, Prometheus metrics), its parity test against the Python reference, a load generator and a Dockerfile.
- `src/fdm/release/`: the gates and the three ways of deciding. `fdm release <model>` runs the ladder; `.github/workflows/model-release.yml` runs it in CI and fails if a stage stops the model.
- `src/fdm/ops/`: the stock stream (partitions, consumer lag, stalls) and the capacity model (Erlang C over all cores, autoscaling with start-up delays, scheduled floors, shedding).
- `infra/terraform/`: AKS with a tainted autoscaling serving pool, Event Hubs, serverless Cosmos DB, Blob, managed Prometheus and a least-privilege workload identity.
- `deploy/`: the Helm chart (KEDA CPU + cron floors, PDB, zone spread, hardened containers) and the Prometheus SLO rules; [docs/RUNBOOK.md](docs/RUNBOOK.md) is where every alert points.
- `dashboard/`: React dashboard for the platform team (Framer Motion, feature folders, loading, error and empty states).
- `docs/`: ADRs, the [runbook](docs/RUNBOOK.md) and the [held-out log](docs/HELDOUT_LOG.md).

## Run it

```bash
pip install -e ".[dev]"
pytest -q && (cd gateway && go test ./...)
(cd gateway && go run ./cmd/loadgen -out ../results/loadtest.json)   # optional: measures this machine
fdm dev                      # the whole dev study, about ten minutes
fdm export && fdm readme     # parity fixtures, dashboard data, this README
fdm release cand_better      # the release ladder for one model
(cd gateway && go run ./cmd/gateway -snapshot testdata/snapshot.json)
cd dashboard && npm ci && npm run dev
```

The study took {{seconds}} s on a laptop.

## Pre-registered claims

Written after the dev run, committed, then checked once on a held-out world generated from a different seed.

{{claims_table}}

## Limits

- **The retailer is simulated.** Catalogue, stock, customers, clicks, purchases and returns are generated with known truth, scaled down (about 10,000 items, 30,000 customers). The numbers compare designs under the same assumptions; they are not a forecast of a real shop.
- **The two-tower model is simulated** as true taste plus noise that shrinks with interactions; ranking models are linear over six features. The platform around them (freshness, gates, serving, capacity) is the subject.
- **The return-risk model's coefficients are set, not fitted**, in `configs/platform.yml`; in production they would be fitted on settled orders and recalibrated.
- **Capacity numbers use assumed traffic, start-up times and prices**, with a measured service time for brute-force retrieval; an ANN index would lower it.
- **Terraform is validated, not applied**; Helm is linted and rendered, not deployed.
