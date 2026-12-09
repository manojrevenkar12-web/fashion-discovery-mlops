"""
fdm: the one entry point.

  fdm dev        run the study on the dev world; writes results/dev.json and checks claims if they exist
  fdm claims     check configs/claims.yml against results/dev.json
  fdm heldout    run the held-out world once, at a committed claims commit; writes a lock and refuses a second run
  fdm readme     regenerate README.md and docs/charts from results/
  fdm export     write the gateway's parity fixtures and the dashboard's data
  fdm release    run the release ladder for one candidate model and fail if it would not ship (used by CI)

The capacity study reads results/loadtest.json, written by `cd gateway && go run ./cmd/loadgen -out ../results/loadtest.json`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys

import yaml

from fdm.evals.claims import evaluate
from fdm.study.sim import ROOT

RESULTS = ROOT / "results"


def _write(name: str, data) -> None:
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / name).write_text(json.dumps(data, indent=1, sort_keys=True, default=str) + "\n")


def _claims() -> list[dict]:
    return yaml.safe_load((ROOT / "configs" / "claims.yml").read_text())["claims"]


def _print_claims(rs: list[dict]) -> None:
    for r in rs:
        print(f"{'holds' if r['holds'] else 'FAILS'}  {r['id']:<44} {r['lhs']:.4g} vs {r['rhs']:.4g}")
    print(f"{sum(r['holds'] for r in rs)}/{len(rs)} claims hold")


def cmd_dev(_args) -> int:
    from fdm.study.run import run_split
    res = run_split("dev")
    _write("dev.json", res)
    if (ROOT / "configs" / "claims.yml").exists():
        rs = evaluate(res, _claims())
        _write("claims-dev.json", rs)
        _print_claims(rs)
    print(f"dev study done in {res['seconds']} s")
    return 0


def cmd_claims(_args) -> int:
    res = json.loads((RESULTS / "dev.json").read_text())
    rs = evaluate(res, _claims())
    _write("claims-dev.json", rs)
    _print_claims(rs)
    return 0 if all(r["holds"] for r in rs) else 1


def cmd_heldout(_args) -> int:
    from fdm.study.run import run_split
    if (RESULTS / "heldout.lock").exists():
        print("results/heldout.lock exists: the held-out world has been run. It runs once.", file=sys.stderr)
        return 1
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "src", "configs"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if dirty:
        print(f"src/ or configs/ has uncommitted changes; commit the claims first:\n{dirty}", file=sys.stderr)
        return 1
    if not (ROOT / "configs" / "claims.yml").exists():
        print("configs/claims.yml is missing: write and commit the claims before the held-out run", file=sys.stderr)
        return 1
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    res = run_split("heldout")
    _write("heldout.json", res)
    digest = hashlib.sha256((RESULTS / "heldout.json").read_bytes()).hexdigest()[:16]
    (RESULTS / "heldout.lock").write_text(f"claims_commit: {commit}\nresults_sha256_16: {digest}\n")
    rs = evaluate(res, _claims())
    _write("claims-heldout.json", rs)
    _print_claims(rs)
    return 0


def cmd_readme(_args) -> int:
    from fdm.report.readme import render
    render(ROOT)
    print("README.md and docs/charts regenerated")
    return 0


def cmd_export(_args) -> int:
    from fdm.report.export import dashboard, parity_fixtures
    from fdm.study.sim import make_world, run
    w = make_world("dev")
    r = run(w, "streaming", days=(0, 11), capture_day=10)
    parity_fixtures(w, r.capture, ROOT)
    src = RESULTS / ("heldout.json" if (RESULTS / "heldout.json").exists() else "dev.json")
    dashboard(json.loads(src.read_text()), ROOT)
    print("gateway/testdata and dashboard/public/data written")
    return 0


def cmd_release(args) -> int:
    from fdm.release import ladder
    from fdm.study.sim import Plan, make_world, run
    w = make_world("dev")
    base = run(w, "streaming", Plan(), (0, w.pcfg["release"]["start_day"]))
    st = ladder.stages(w, args.candidate, base.logs)
    dec = ladder.decisions(w, st)["platform"]
    print(json.dumps({"candidate": args.candidate, **dec, "stages": {k: {kk: vv for kk, vv in v.items() if kk != "psi"}
                                                                       for k, v in st.items() if k != "days"}}, indent=1, default=str))
    return 0 if dec["ship"] else 2


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fdm", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn in (("dev", cmd_dev), ("claims", cmd_claims), ("heldout", cmd_heldout), ("readme", cmd_readme), ("export", cmd_export)):
        sub.add_parser(name).set_defaults(fn=fn)
    s = sub.add_parser("release")
    s.add_argument("candidate")
    s.set_defaults(fn=cmd_release)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
