# SKILLS.md

Repeatable tasks, step by step.

## Ship a new ranking model
1. Add it under `models` in `configs/platform.yml` (weights over the six features).
2. `fdm release <name>`: offline floor on position-debiased NDCG, shadow skew check, interleaving, returns-aware canary. Exit code 0 means it ships; 2 means a stage stopped it, and the JSON says which and why.
3. Open a pull request; the `model-release` workflow runs the same ladder and must pass.

## Add a ranking feature
1. Compute it in `platform/ranking.py: raw_features` from observed data only.
2. Mirror it in `platform/serve_ref.py` and `gateway/serve/rank.go: features`.
3. `fdm export` to regenerate the parity fixtures; `go test ./...` and `pytest` must pass.
4. Re-run `fdm dev`; check `designs` and `release` before and after.

## Prepare for a known peak (Black Friday, a limited drop)
1. Forecast peak requests per second; set `capacity.normal_peak_rps` and the peak factor, re-run `fdm dev`, read `capacity`.
2. Set the KEDA cron floors in `deploy/helm/discovery-gateway/values.yaml` (`keda.prescale`) to the `hpa_prescale` floor.
3. Check `serving_max_nodes` in Terraform covers the peak replicas.
4. Confirm the stock stream has headroom: `incident.brand_key` shows what a hot key does at peak.

## Respond to a stale-stock page
See [docs/RUNBOOK.md](docs/RUNBOOK.md#stock-stale).

## Run the held-out world
1. Write claims in `configs/claims.yml` from dev results only; commit `src/` and `configs/`.
2. `fdm heldout` (once). Then `fdm export && fdm readme`, and record the outcome in `docs/HELDOUT_LOG.md`.
