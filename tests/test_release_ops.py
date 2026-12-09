import numpy as np

from fdm.ops import capacity as cap
from fdm.release import gates
from fdm.release.ladder import decisions
from fdm.study.sim import _team_draft


def _rec(n, arm, est, bag, orders, day=8):
    return {"day": np.full(n, day), "arm": np.full(n, arm), "est_net": est, "bag_add": bag, "orders": orders,
            "credit_a": np.zeros(n), "credit_b": np.zeros(n)}


def _cat(a, b):
    return {k: np.concatenate([a[k], b[k]]) for k in a}


def test_canary_blocks_a_returns_heavy_model():
    r = np.random.default_rng(1)
    ctrl = _rec(6000, 0, r.normal(0.2, 1, 6000), r.poisson(0.5, 6000), r.poisson(0.18, 6000))
    worse = _rec(2000, 1, r.normal(0.0, 1, 2000), r.poisson(0.55, 2000), r.poisson(0.2, 2000))
    g = {"est_net_per_session": -0.04, "bag_add_rate": -0.15}
    v = gates.canary(_cat(ctrl, worse), (8, 9), g)
    assert not v["pass"] and v["failed"] == ["est_net"]
    same = _rec(2000, 1, r.normal(0.2, 1, 2000), r.poisson(0.5, 2000), r.poisson(0.18, 2000))
    assert gates.canary(_cat(ctrl, same), (8, 9), g)["pass"]
    ab = gates.ab_conversion(_cat(ctrl, worse), (8, 9), 0.05)
    assert ab["ship"]                    # more orders: a conversion test would ship it


def test_shadow_finds_training_serving_skew():
    train = np.random.default_rng(0).normal(size=(500, 6))
    serve = train.copy()
    assert gates.shadow([(serve, train)], 0.01)["pass"]
    serve[:, 4] -= 4.6
    v = gates.shadow([(serve, train)], 0.01)
    assert not v["pass"] and v["worst"] == "price_fit"


def test_team_draft_interleaving_is_fair_and_complete():
    a = np.arange(16)
    b = np.arange(100, 116)
    out, team = _team_draft(a, b, 7)
    assert len(set(out)) == 16 and abs(int((team == 1).sum()) - int((team == 2).sum())) <= 1
    same, t2 = _team_draft(a, a, 7)
    assert (np.sort(same) == a).all()


def test_ladder_stops_at_first_failing_stage(world):
    st = {"offline": {"pass": True}, "shadow": {"pass": False}, "interleave": {"pass": True}, "canary": {"pass": True},
          "ab": {"ship": True}, "days": {"shadow": [7, 8], "interleave": [8, 10], "canary": [10, 15]}}
    d = decisions(world, st)
    assert d["platform"] == {"ship": False, "decided_day": 8, "stopped_at": "shadow"}
    assert d["ab_conversion"]["ship"] and d["offline_only"]["ship"]


def test_capacity_queueing_and_policies(world):
    assert cap.erlang_c(10, 5.0) < cap.erlang_c(10, 9.0) < 1
    assert cap.p99_ms(100, 4, 10) < cap.p99_ms(380, 4, 10) < cap.p99_ms(399, 4, 10)
    assert cap.p99_ms(500, 4, 10) == float("inf")
    c = world.pcfg["capacity"]
    days = (world.cfg["peak"]["days"][0] - 1, world.cfg["peak"]["days"][0] + 1)
    lam = cap.traffic(c, world.cfg, days, 1)
    static = cap.simulate("static_normal", lam, c, world.cfg, 10.0, 120, days)
    peak = cap.simulate("static_peak", lam, c, world.cfg, 10.0, 120, days)
    assert static["error_share"] > 0.01 and peak["error_share"] == 0 and peak["cost_gbp"] > static["cost_gbp"]
