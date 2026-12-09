# AGENTS.md

How to work in this repository (people and coding agents alike).

## Fast feedback

```bash
pip install -e ".[dev]"
ruff check src tests && pytest -q          # seconds
cd gateway && go vet ./... && go test ./... # parity with the Python reference included
fdm dev && fdm claims                       # about ten minutes: the whole dev study
fdm export && fdm readme                    # parity fixtures, dashboard data, README and charts
cd dashboard && npm test && npm run build
```

## Invariants

1. **Truth stays in `world/`.** The catalogue's true styles and fits, customers' sizes and tastes, clicks, purchases and returns live in `world/`. Platform code (`platform/`, `release/`, `ops/`) decides only from what it has observed (`platform/observed.py`). The one exception is `platform/embeddings.py`, which synthesises what a trained two-tower model would output and is documented as such.
2. **Same luck for every design.** Every random draw is keyed by named inputs (`lib/keyed.py`): session, item, purpose. Two designs that show a customer the same item see the same click, purchase and return.
3. **One serving algorithm, three implementations, kept equal.** The study's batch path (`study/sim.py`), the Python reference (`platform/serve_ref.py`) and the Go gateway (`gateway/serve`) must agree. `go test` checks the gateway against fixtures the reference produced; `pytest` checks the reference against the batch scoring.
4. **Value is measured after returns.** Every design and release is scored on returns-adjusted value per session, never on clicks or orders alone.
5. **A model ships only through the ladder.** Offline floor, shadow skew check, interleaving, returns-aware canary. `fdm release <model>` runs it; the `model-release` workflow fails if any stage stops the model.
6. **Settings live in `configs/`.** Rates, thresholds, capacities, prices, SLOs. Infrastructure settings that mirror them (`deploy/`, `infra/`) are checked against them in `tests/test_infra.py`.
7. **Generated files are generated.** `README.md`, `docs/charts/*`, `results/*`, `gateway/testdata/*` and `dashboard/public/data/*` come from `fdm dev`, `fdm export` and `fdm readme`. Edit `docs/README.template.md` and the code instead.
8. **Held-out runs once.** `fdm heldout` needs a clean, committed `src/` and `configs/`, writes `results/heldout.lock`, and refuses a second run. Record what you learned in `docs/HELDOUT_LOG.md`.

## Conventions

- Python 3.11+, numpy and pyyaml only at runtime; ruff (E, F, I, B). Go standard library only; `gofmt`.
- Terraform pinned to one provider version; `terraform fmt` clean. Helm values that mirror the capacity study are tested.
- New ranking feature: add it to `platform/ranking.py`, `serve_ref.py` and `gateway/serve/rank.go` together, regenerate fixtures with `fdm export`, and make the parity test pass.
- Commit messages say what changed and why; results commits say which command produced them.
