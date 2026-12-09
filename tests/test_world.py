import numpy as np

from fdm.lib.keyed import normal, tag, uniform
from fdm.world import behaviour as bh
from fdm.world.sessions import for_day


def test_keyed_draws_depend_on_keys_not_order():
    a = uniform(tag("x"), np.array([1, 2, 3]), np.array([7, 7, 7]))
    b = uniform(tag("x"), np.array([3, 2, 1]), np.array([7, 7, 7]))[::-1]
    assert np.allclose(a, b) and 0 <= a.min() and a.max() < 1
    z = normal(tag("y"), np.arange(20000))
    assert abs(z.mean()) < 0.05 and abs(z.std() - 1) < 0.05


def test_catalogue_churns_and_has_a_drop(world):
    cat, cfg = world.cat, world.cfg
    new = cat.arrive_day >= 0
    assert new.sum() == cfg["arrivals_per_day"] * cfg["days"]
    assert 0.04 < new.sum() / 7 / cfg["items_initial"] * 7 / (cfg["days"] / 7) < 0.08   # about 6% of the catalogue a week
    drop = cat.brand == cfg["drop"]["brand"]
    assert (np.isclose(cat.arrive_day, cfg["drop"]["day"] + cfg["drop"]["hour"] / 24) & drop).sum() == cfg["drop"]["items"]
    first = int(np.where(drop & np.isclose(cat.arrive_day, cfg["drop"]["day"] + cfg["drop"]["hour"] / 24))[0][0])
    assert cat.hype(cfg["drop"]["day"] + 0.5, cfg)[first] > 2


def test_sessions_are_the_same_for_every_design(world):
    c = world.cust
    a = for_day(world.seed, 3, world.cfg, c.activity, c.fav_category, world.cat.category, world.cat.arrive_day <= 3, world.cat.popularity)
    b = for_day(world.seed, 3, world.cfg, c.activity, c.fav_category, world.cat.category, world.cat.arrive_day <= 3, world.cat.popularity)
    assert (a.sid == b.sid).all() and (a.anchor == b.anchor).all() and np.all(np.diff(a.hour) >= 0)
    peak = for_day(world.seed, world.cfg["peak"]["days"][0], world.cfg, c.activity, c.fav_category)
    assert len(peak.sid) == int(world.cfg["sessions_per_day"] * world.cfg["peak"]["traffic_factor"])
    assert (a.anchor[a.search] == -1).all() and (a.anchor[~a.search] >= 0).all()


def test_returns_cost_money_and_follow_fit_and_taste(world):
    b, econ = world.cfg["behaviour"], world.cfg["economics"]
    good = bh.return_prob(np.array([0]), np.array([0]), np.array([0.9]), np.array([0.0]), b)
    bad = bh.return_prob(np.array([1]), np.array([-1]), np.array([0.2]), np.array([1.5]), b)
    assert bad[0] > good[0] + 0.5
    v = bh.order_value(np.array([40.0, 40.0]), np.array([False, True]), econ)
    assert v[0] > 0 > v[1]
