import json
from pathlib import Path

import numpy as np

from fdm.ops.eventhub import Hub, partition_of
from fdm.platform import embeddings as emb
from fdm.platform.ranking import ndcg_at, psi, raw_features, score
from fdm.platform.serve_ref import recommend
from fdm.platform.stockview import StockView

ROOT = Path(__file__).resolve().parents[1]


def test_embeddings_sharpen_with_interactions(world):
    ids = np.arange(500)
    few = emb.items_learned(world.cat.style, ids, np.zeros(world.cat.n), world.pcfg["embeddings"], world.seed, 0)
    many = emb.items_learned(world.cat.style, ids, np.full(world.cat.n, 500.0), world.pcfg["embeddings"], world.seed, 0)
    cold = emb.items_cold(world.cat.style, ids, world.pcfg["embeddings"], world.seed)
    cos = lambda e: float((e * world.cat.style[ids]).sum(1).mean())
    assert cos(many) > cos(few) > cos(cold)


def test_stock_view_reads_through_partition_lag():
    v = StockView()
    for g in range(5):
        v.record(g, np.full((4, 2), 10 - g))
    part = np.array([0, 1, 0, 1])
    s = v.lagged(4.5, np.array([0.0, 3.0]), part)
    assert (s[part == 0] == 6).all() and (s[part == 1] == 9).all()


def test_hub_stall_and_drain():
    cfg = {"partitions": 2, "events_per_bag_add": 1, "events_per_order": 1, "background_per_hour": 0,
           "consumer_capacity_per_partition_per_hour": 100}
    h = Hub(cfg, np.array([0, 1]))
    assert h.hour(np.array([0] * 50), np.array([], int)).max() < 0.1
    h.stalled[:] = True
    for _ in range(3):
        lag = h.hour(np.array([0] * 80), np.array([], int))
    assert lag[0] >= 3
    h.stalled[:] = False
    lag = h.hour(np.array([], int), np.array([], int))
    assert 0 < lag[0] < 3
    assert len(set(partition_of(1000, np.zeros(1000, int), "brand", 8))) == 1          # one brand, one consumer
    assert len(set(partition_of(1000, np.zeros(1000, int), "item", 8))) == 8


def test_features_and_metrics():
    ctx = {"orders_7d": np.array([0.0, 9.0]), "clicks_2d": np.array([0.0, 8.0]), "clicks_7d": np.array([7.0, 14.0]),
           "arrive_seen": np.array([-30.0, 9.5]), "price": np.array([20.0, 40.0]), "ret_rate": np.array([0.3, 0.5]),
           "typical_price": np.array([40.0])}
    raw = raw_features(np.array([[0.5, 0.9]]), np.array([[0, 1]]), ctx, 10.0)
    assert raw.shape == (1, 2, 6) and raw[0, 1, 3] == 1 and raw[0, 1, 4] == 0 and raw[0, 1, 2] > raw[0, 0, 2]
    bug = raw_features(np.array([[0.5, 0.9]]), np.array([[0, 1]]), ctx, 10.0, price_scale=100)
    assert bug[0, 1, 4] < -4
    assert ndcg_at(np.array([[2.0, 1.0]]), np.array([[1, 0]]), np.array([[True, True]])) == 1.0
    assert ndcg_at(np.array([[1.0, 2.0]]), np.array([[1, 0]]), np.array([[True, True]])) < 1.0
    x = np.random.default_rng(0).normal(size=5000)
    assert psi(x, x) < 0.01 and psi(x, x + 2) > 1


def test_reference_matches_batch_scoring():
    snap = json.loads((ROOT / "gateway/testdata/snapshot.json").read_text())
    fx = json.loads((ROOT / "gateway/testdata/requests_prod_v1.json").read_text())
    for f in fx[:30]:
        assert recommend(snap, f["request"])["items"] == f["expected"]
    # the same request scored in batch with the study's numpy path ranks the reference's top item first
    items = snap["items"]
    f = next(x for x in fx if x["request"]["category"] < 0 and x["request"]["anchor"] < 0)
    E = np.array([it["emb"] for it in items])
    u = np.array(f["request"]["user"])
    ok = np.array([it["stock"][f["request"]["size"]] > 0 for it in items])
    aff = np.where(ok, E @ u, -np.inf)
    top = np.argsort(-aff)[: snap["retrieval_candidates"]]
    ctx = {k: np.array([it[k] for it in items]) for k in ("orders_7d", "clicks_2d", "clicks_7d", "price", "ret_rate")}
    ctx["arrive_seen"] = np.array([it["arrive"] for it in items])
    ctx["typical_price"] = np.array([f["request"]["typical_price"]])
    from fdm.platform.ranking import Model
    m = Model("prod_v1", np.array(snap["model"]["weights"]))
    sc = score(raw_features(aff[top][None, :], top[None, :], ctx, f["request"]["now"]), m,
               {"mean": np.array(snap["mean"]), "std": np.array(snap["std"])})
    assert items[top[int(np.argmax(sc[0]))]]["id"] == f["expected"][0]
