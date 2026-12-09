"""
The engine: one run of the retailer through a window of days under one platform configuration.

Each day the platform retrains and rebuilds its index (02:00). Each hour it records the stock stream, works out each
partition's consumer lag, builds the availability it believes, and serves that hour's sessions (carousel or search)
through retrieval, ranking and filters. The world then answers: clicks, bag adds that fail on sold-out sizes, orders,
and returns that arrive days later. Everything the platform uses comes from what it has observed.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import yaml

from fdm.lib.keyed import rng, tag, uniform
from fdm.ops.eventhub import Hub, partition_of
from fdm.platform import embeddings as emb
from fdm.platform.observed import Observed
from fdm.platform.ranking import models, raw_features, score
from fdm.platform.stockview import StockView
from fdm.world import behaviour as bh
from fdm.world import catalogue as wcat
from fdm.world import customers as wcust
from fdm.world.sessions import for_day

ROOT = Path(__file__).resolve().parents[3]


def load(name: str) -> dict:
    return yaml.safe_load((ROOT / "configs" / f"{name}.yml").read_text())


@dataclass
class World:
    split: str
    seed: int
    cfg: dict
    pcfg: dict
    cat: wcat.Catalogue
    cust: wcust.Customers
    norm: dict = field(default_factory=dict)
    history: Observed = None

    @property
    def days(self) -> int:
        return self.cfg["days"]


def make_world(split: str) -> World:
    cfg, pcfg = load("world"), load("platform")
    seed = cfg["splits"][split]["seed"]
    cat = wcat.build(seed, cfg)
    cust = wcust.build(seed, cfg, cat.style, cat.category)
    w = World(split, seed, cfg, pcfg, cat, cust)
    w.history = _history(w)
    w.norm = _norm(w)
    return w


def _history(w: World) -> Observed:
    """What the platform logged in the week before the window: counts driven by appeal, nothing more."""
    r = rng(w.seed, "history")
    H = w.cfg["history_days"]
    obs = Observed(w.cat.n, w.cust.n, w.days, H)
    live = w.cat.arrive_day < 0
    for d in range(H):
        lam = np.where(live, w.cat.popularity * 1.6, 0.0)
        clicks = r.poisson(lam)
        obs.clicks_by_day[d] = clicks
        obs.orders_by_day[d] = r.binomial(clicks, 0.2)
    obs.item_inter[:] = obs.clicks_by_day[:H].sum(0) * 3
    # orders old enough for their returns to have come back (several weeks of them), returned at each item's true rate
    # for a typical customer: fit that disagrees with most people, and hype, show up in an item's return history
    o = obs.orders_by_day[:H].sum(0) * 4
    b = w.cfg["behaviour"]
    misfit = np.where(w.cat.fit == 0, 0.2, 0.5)
    p = np.clip(b["return_base"] + b["return_misfit"] * misfit + b["return_low_affinity"] * (1 - 0.64) / 2
                + b["return_hype"] * np.minimum(w.cat.hype(-3, w.cfg), 1.5), 0, 0.95)
    obs.orders_old[:] = o
    obs.returns_seen[:] = r.binomial(o.astype(int), p)
    obs.cust_inter[:] = r.poisson(w.cust.activity * 4)
    obs.cust_orders[:] = r.poisson(w.cust.activity * 0.8)
    obs.cust_spend[:] = obs.cust_orders * w.cust.price_comfort * np.exp(r.normal(0, 0.2, w.cust.n))
    return obs


def _norm(w: World) -> dict:
    """Training statistics of the features: production serving on the first day, nightly index."""
    s = for_day(w.seed, 0, w.cfg, w.cust.activity, w.cust.fav_category)
    ids = np.where(w.cat.arrive_day <= 0)[0]
    E = emb.items_learned(w.cat.style, ids, w.history.item_inter, w.pcfg["embeddings"], w.seed, 0)
    take = np.arange(min(1500, len(s.sid)))
    U = emb.users(w.cust.style, s.customer[take], w.history.cust_inter, w.pcfg["embeddings"], w.seed, 0)
    aff = U @ E.T
    R = 60
    top = np.argpartition(-aff, R, axis=1)[:, :R]
    a = np.take_along_axis(aff, top, 1)
    ctx = _ctx(w, w.history, 0, s.customer[take])
    raw = raw_features(a, ids[top], ctx, 0.0).reshape(-1, 6)
    return {"mean": raw.mean(0), "std": np.maximum(raw.std(0), 1e-3), "train_raw": raw}


def _ctx(w: World, obs: Observed, day: int, customers: np.ndarray) -> dict:
    c = obs.snapshot_counts(day)
    typical = np.where(obs.cust_orders[customers] > 0, obs.cust_spend[customers] / np.maximum(obs.cust_orders[customers], 1), 30.0)
    return {**c, "price": w.cat.price, "arrive_seen": w.cat.arrive_day, "typical_price": typical.astype(np.float32)}


@dataclass
class Plan:
    """Which model serves whom, day by day. mode: off | shadow | interleave | canary | ab | full."""
    control: str = "prod_v1"
    candidate: str | None = None
    modes: dict = field(default_factory=dict)      # day -> (mode, share)
    salt: str = "release"

    def on(self, day: int) -> tuple[str, float]:
        return self.modes.get(day, ("off", 0.0))


@dataclass
class Run:
    rec: dict
    shadow_raw: list
    logs: dict
    lags: list
    alerts: list
    new_impressions: np.ndarray
    capture: dict | None = None


def run(w: World, design: str = "streaming", plan: Plan | None = None, days: tuple[int, int] | None = None,
        hub_key: str | None = None, alerting: str = "none", incident: bool = False,
        log_days: tuple[int, int] = (0, 7), capture_day: int | None = None) -> Run:
    plan = plan or Plan()
    cfg, pcfg, cat, cust = w.cfg, w.pcfg, w.cat, w.cust
    dz = pcfg["designs"][design]
    lo, hi = days or (0, w.days)
    mdl = models(pcfg)
    stock = cat.stock.copy()
    obs = copy.deepcopy(w.history)
    view = StockView()
    hub_cfg = dict(pcfg["eventhub"])
    if hub_key:
        hub_cfg["key"] = hub_key
    part = partition_of(cat.n, cat.brand, hub_cfg["key"], hub_cfg["partitions"])
    hub = Hub(hub_cfg, part)
    slo_h = pcfg["slo"]["stock_freshness_minutes"] / 60
    b, econ = cfg["behaviour"], cfg["economics"]
    rec: dict[str, list] = {k: [] for k in ["day", "hour", "arm", "slots", "oos", "new", "clicks", "bag_fail", "bag_add", "orders",
                                             "gross", "net", "est_net", "returns", "search", "credit_a", "credit_b", "customer"]}
    shadow_raw, lags, alerts = [], [], []
    logs = {"raw": [], "clicks": [], "valid": []}
    new_impr = np.zeros(cat.n, np.int32)
    sync_parts = np.zeros(hub_cfg["partitions"], bool)
    capture = None
    arm_u = uniform(tag("arm", plan.salt), np.arange(cust.n))
    restart_at = None
    for day in range(lo, hi):
        obs.settle_returns(day)
        # nightly retrain and rebuild
        night_ids = np.where(cat.arrive_day <= day)[0]
        E_night = emb.items_learned(cat.style, night_ids, obs.item_inter, pcfg["embeddings"], w.seed, day)
        today_new = np.where((cat.arrive_day > day) & (cat.arrive_day < day + 1))[0]
        E_cold = emb.items_cold(cat.style, today_new, pcfg["embeddings"], w.seed) if len(today_new) else np.zeros((0, cfg["dim"]), np.float32)
        s = for_day(w.seed, day, cfg, cust.activity, cust.fav_category, cat.category, cat.arrive_day <= day, cat.popularity)
        U_all = emb.users(cust.style, s.customer, obs.cust_inter, pcfg["embeddings"], w.seed, day)
        ctx_day = _ctx(w, obs, day, s.customer)
        hype_day = cat.hype(day + 0.5, cfg)
        mode, share = plan.on(day)
        night_snap = stock.copy()
        if day == capture_day:
            capture = {"ids": night_ids, "E": E_night, "stock": stock.copy(), "ctx": ctx_day, "sessions": s, "U": U_all, "day": day}
        precomputed = None
        if dz["serving"] == "batch":
            precomputed = _precompute(w, obs, day, night_ids, E_night, night_snap, mdl[plan.control], np.unique(s.customer[~s.search]))
        for h in range(24):
            g = day * 24 + h
            view.record(g, stock)
            if incident:
                inc = pcfg["incident"]
                if (day, h) == (inc["day"], inc["hour"]):
                    hub.stalled[:] = True          # the consumer group crash-loops on the bad event
                if alerting == "none" and (day, h) == tuple(inc["noticed_without_alert"]):
                    hub.stalled[:] = False
                if restart_at is not None and (day, h) >= restart_at:
                    hub.stalled[:] = False
            sel = np.where((s.hour >= h) & (s.hour < h + 1))[0]
            now = day + (h + 0.5) / 24
            lag = hub.lag_hours.copy()
            lag_eff = np.where(sync_parts, 0.0, lag)
            # index for this hour
            if dz["index"] == "streaming":
                vis = cat.arrive_day[today_new] * 24 <= g + 1 - pcfg["index"]["stream_ingest_minutes"] / 60
                ids = np.concatenate([night_ids, today_new[vis]])
                E = np.vstack([E_night, E_cold[vis]])
            else:
                ids, E = night_ids, E_night
            # availability the platform believes
            if dz["availability"] == "nightly_any_size":
                avail = (night_snap[ids] > 0).any(1)[None, :].repeat(cfg["sizes"], 0)
            else:
                believed = view.lagged(g + 0.5, lag_eff, part)[ids]
                avail = (believed > 0).T if dz["availability"] == "stream_size" else (believed > 0).any(1)[None, :].repeat(cfg["sizes"], 0)
            if len(sel):
                out = _serve_hour(w, obs, s, sel, ids, E, U_all, ctx_day, avail, mdl, plan, mode, share, arm_u, precomputed, now, dz)
                bag_items, order_items = _respond(w, s, sel, out, stock, hype_day, obs, day, h, ctx_day, rec, econ, b, logs if log_days[0] <= day < log_days[1] else None, new_impr, now)
                if out.get("shadow") is not None:
                    shadow_raw.append(out["shadow"])
            else:
                bag_items = order_items = np.zeros(0, np.int64)
            bgf = cfg["peak"]["traffic_factor"] if day in cfg["peak"]["days"] else 1.0
            lag_end = hub.hour(bag_items, order_items, bgf)
            lags.append({"day": day, "hour": h, "lag_minutes": [round(float(x) * 60, 1) for x in lag_end],
                         "events": [int(x) for x in hub.last_events]})
            if alerting == "slo":
                burning = lag_end > slo_h
                newly = burning & ~sync_parts
                if newly.any():
                    if incident and hub.stalled.any() and restart_at is None:
                        rh = pcfg["incident"]["restart_hours_after_page"]
                        restart_at = (day + (h + rh) // 24, (h + rh) % 24)
                    alerts.append({"day": day, "hour": h, "partitions": [int(p) for p in np.where(newly)[0]],
                                   "max_lag_minutes": round(float(lag_end.max()) * 60, 1),
                                   "action": "page on-call; serve-time stock check for the lagging partitions"})
                sync_parts = sync_parts | burning
                sync_parts &= ~(lag_end <= slo_h / 2) | burning
    for k in rec:
        rec[k] = np.concatenate(rec[k]) if rec[k] else np.zeros(0)
    return Run(rec, shadow_raw, logs, lags, alerts, new_impr, capture)


def _precompute(w: World, obs: Observed, day: int, ids, E, snap, model, who: np.ndarray) -> dict:
    """Status quo batch: top-16 per customer computed at 02:00 and stored, served as-is all day, whatever page it sits on.
    (Computed here only for the customers who visit, which gives the same slates as computing it for everyone.)"""
    k = w.cfg["slots"]["carousel"]
    avail = (snap[ids] > 0).any(1)
    U = emb.users(w.cust.style, who, obs.cust_inter, w.pcfg["embeddings"], w.seed, day)
    ctx = _ctx(w, obs, day, who)
    out = np.full((w.cust.n, k), -1, np.int64)
    R = w.pcfg["retrieval_candidates"]
    for c0 in range(0, len(who), 3000):
        sl = slice(c0, min(len(who), c0 + 3000))
        aff = U[sl] @ E.T
        aff[:, ~avail] = -np.inf
        top = np.argpartition(-aff, R, axis=1)[:, :R]
        a = np.take_along_axis(aff, top, 1)
        sub = {**ctx, "typical_price": ctx["typical_price"][sl]}
        raw = raw_features(np.where(np.isfinite(a), a, -1), ids[top], sub, day)
        sc = score(raw, model, w.norm)
        sc = np.where(np.isfinite(a), sc, -np.inf)
        o = np.argsort(-sc, 1)[:, :k]
        out[who[sl]] = ids[np.take_along_axis(top, o, 1)]
    return {"slates": out}


def _rank(w, model, a, cand_ids, ctx, now, bug_ok=True):
    scale = 100.0 if (model.serving_bug == "price_in_pence" and bug_ok) else 1.0
    raw = raw_features(np.where(np.isfinite(a), a, -1), cand_ids, ctx, now, price_scale=scale)
    sc = np.where(np.isfinite(a), score(raw, model, w.norm), -np.inf)
    return sc, raw


def _serve_hour(w, obs, s, sel, ids, E, U_all, ctx_day, avail, mdl, plan, mode, share, arm_u, precomputed, now, dz):
    cfg = w.cfg
    cust = s.customer[sel]
    U = U_all[sel].copy()
    anc = s.anchor[sel]
    pos = np.full(w.cat.n, -1, np.int64)
    pos[ids] = np.arange(len(ids))
    has = (anc >= 0) & (pos[np.maximum(anc, 0)] >= 0)
    if has.any():
        aw = cfg["anchor_weight"]
        v = (1 - aw) * U[has] + aw * E[pos[anc[has]]]
        U[has] = v / np.linalg.norm(v, axis=1, keepdims=True)
    aff = U @ E.T
    allowed = avail[w.cust.size[cust]]
    srch = s.search[sel]
    if srch.any():
        allowed = allowed & np.where(srch[:, None], w.cat.category[ids][None, :] == s.query_cat[sel][:, None], True)
    if has.any():
        allowed[np.where(has)[0], pos[anc[has]]] = False          # never recommend the page's own product
    aff = np.where(allowed, aff, -np.inf)
    R = min(w.pcfg["retrieval_candidates"], aff.shape[1] - 1)
    top = np.argpartition(-aff, R, axis=1)[:, :R]
    a = np.take_along_axis(aff, top, 1)
    cand_ids = ids[top]
    ctx = {**ctx_day, "typical_price": ctx_day["typical_price"][sel]}
    K = cfg["slots"]["search"]
    arm = np.zeros(len(sel), np.int8)
    if mode in ("canary", "ab", "interleave") and plan.candidate:
        arm = (arm_u[cust] < share).astype(np.int8) * (2 if mode == "interleave" else 1)
    elif mode == "full" and plan.candidate:
        arm[:] = 1
    sc0, raw0 = _rank(w, mdl[plan.control], a, cand_ids, ctx, now)
    out = {"arm": arm, "aff_cand": a, "cand_ids": cand_ids, "shadow": None}
    slates = np.full((len(sel), K), -1, np.int64)
    raws = np.zeros((len(sel), K, raw0.shape[-1]), np.float32)
    o0 = np.argsort(-sc0, 1)[:, :K]
    slates[:] = np.where(np.take_along_axis(sc0, o0, 1) > -np.inf, np.take_along_axis(cand_ids, o0, 1), -1)
    raws[:] = np.take_along_axis(raw0, o0[..., None], 1)
    team = np.zeros((len(sel), K), np.int8)
    if plan.candidate and (arm.any() or mode == "shadow"):
        sc1, raw1 = _rank(w, mdl[plan.candidate], a, cand_ids, ctx, now)
        o1 = np.argsort(-sc1, 1)[:, :K]
        s1 = np.where(np.take_along_axis(sc1, o1, 1) > -np.inf, np.take_along_axis(cand_ids, o1, 1), -1)
        if mode == "shadow":
            _, rawT = _rank(w, mdl[plan.candidate], a, cand_ids, ctx, now, bug_ok=False)
            pick = lambda r: np.take_along_axis(r, o1[..., None], 1)[:, :10].reshape(-1, r.shape[-1])
            out["shadow"] = (pick(raw1), pick(rawT))
        m = arm == 1
        slates[m] = s1[m]
        raws[m] = np.take_along_axis(raw1, o1[..., None], 1)[m]
        for i in np.where(arm == 2)[0]:
            slates[i], team[i] = _team_draft(slates[i], s1[i], s.sid[sel][i])
    if precomputed is not None:
        car = ~srch
        slates[car, : cfg["slots"]["carousel"]] = precomputed["slates"][cust[car]]
    nshow = np.where(srch, cfg["slots"]["search"], cfg["slots"]["carousel"])
    slates[np.arange(K)[None, :] >= nshow[:, None]] = -1
    out.update(slates=slates, raws=raws, team=team)
    return out


def _team_draft(a: np.ndarray, b: np.ndarray, sid: int) -> tuple[np.ndarray, np.ndarray]:
    """Team-draft interleaving: the team with fewer picks picks next (a keyed coin when level), taking its best unpicked item."""
    K = len(a)
    out, team, seen = [], [], set()
    ptr, picks = [0, 0], [0, 0]
    src = (a, b)
    rnd = 0
    while len(out) < K:
        if picks[0] != picks[1]:
            who = 0 if picks[0] < picks[1] else 1
        else:
            who = 0 if uniform(tag("tdi"), np.array([sid]), np.array([rnd]))[0] < 0.5 else 1
            rnd += 1
        for t in (who, 1 - who):
            while ptr[t] < K and (src[t][ptr[t]] < 0 or src[t][ptr[t]] in seen):
                ptr[t] += 1
            if ptr[t] < K:
                who = t
                break
        else:
            break
        item = src[who][ptr[who]]
        out.append(item)
        team.append(who + 1)
        seen.add(item)
        picks[who] += 1
    out += [-1] * (K - len(out))
    team += [0] * (K - len(team))
    return np.array(out, np.int64), np.array(team, np.int8)


def _return_risk(item_rate: float, raw: np.ndarray, m: dict) -> float:
    """The platform's return-risk model: the item's settled return rate, adjusted for how well it matches this customer
    and how much of its pull is hype. Coefficients as fitted offline on settled orders (configs/platform.yml)."""
    return float(np.clip(m["intercept"] + item_rate + m["affinity"] * (raw[0] - m["affinity_ref"]) + m["trend"] * max(float(raw[2]), 0.0), 0.02, 0.95))


def _respond(w, s, sel, out, stock, hype_day, obs, day, h, ctx_day, rec, econ, b, logs, new_impr, now):
    cat, cust = w.cat, w.cust
    slates = out["slates"]
    c = s.customer[sel]
    sid = s.sid[sel]
    valid = slates >= 0
    it = np.maximum(slates, 0)
    intent = cust.style[c].copy()
    anc = s.anchor[sel]
    m = anc >= 0
    if m.any():
        aw = w.cfg["anchor_weight"]
        v = (1 - aw) * intent[m] + aw * cat.style[anc[m]]
        intent[m] = v / np.linalg.norm(v, axis=1, keepdims=True)
    aff = np.einsum("sd,skd->sk", intent, cat.style[it])
    hype = np.where(valid, hype_day[it], 0)
    size = cust.size[c]
    oos = valid & (stock[it, size[:, None]] <= 0)
    new = valid & (now - cat.arrive_day[it] < 1)
    np.add.at(new_impr, slates[new], 1)
    clk = bh.clicks(w.seed, sid, slates, aff, hype, np.where(valid, np.log(cat.popularity[it]), 0), b)
    buy = bh.wants_to_buy(w.seed, sid, slates, b) & clk
    n = len(sel)
    bag_fail = np.zeros(n, np.int32)
    bag_add = np.zeros(n, np.int32)
    orders = np.zeros(n, np.int32)
    gross = np.zeros(n)
    net = np.zeros(n)
    est = np.zeros(n)
    rets = np.zeros(n, np.int32)
    bag_items, order_items = [], []
    ret_rate = ctx_day["ret_rate"]
    si, ki = np.where(clk)
    quit_ = np.zeros(n, bool)
    keep = np.ones(len(si), bool)
    for j, (i, k) in enumerate(zip(si, ki)):
        if quit_[i]:
            keep[j] = False
            continue
        item = slates[i, k]
        if stock[item, size[i]] <= 0:
            bag_fail[i] += 1
            quit_[i] = bh.abandons(w.seed, int(sid[i]), int(item), b)
            continue
        bag_add[i] += 1
        bag_items.append(item)
        if not buy[i, k]:
            continue
        stock[item, size[i]] -= 1
        orders[i] += 1
        order_items.append(item)
        p = bh.return_prob(cat.fit[item], cust.fit_pref[c[i]], aff[i, k], hype[i, k], b)
        r, lag = bh.returned(w.seed, np.array([sid[i]]), np.array([item]), np.array([p]), econ["returns_arrive_days"])
        r, lag = bool(r[0]), float(lag[0])
        price = cat.price[item]
        gross[i] += price
        net[i] += float(bh.order_value(np.array([price]), np.array([r]), econ)[0])
        p_est = _return_risk(ret_rate[item], out["raws"][i, k], w.pcfg["return_model"])
        est[i] += (price * econ["margin_rate"] - econ["fulfil_cost"]) - p_est * (price * econ["margin_rate"] + econ["return_cost"])
        rets[i] += int(r)
        obs.pending.append((day + (lag if r else econ["returns_arrive_days"][1]), int(item), int(r)))
    if si.size:
        si, ki = si[keep], ki[keep]
        clk = clk.copy()
        clk[:] = False
        clk[si, ki] = True
        obs.add_clicks(day, slates[si, ki], c[si])
    if order_items:
        oi = np.array(order_items)
        oc = np.concatenate([np.full(o, cc) for o, cc in zip(orders, c) if o])
        obs.add_orders(day, oi, oc, cat.price[oi])
    team = out["team"]
    rec["day"].append(np.full(n, day))
    rec["hour"].append(np.full(n, h))
    rec["arm"].append(out["arm"])
    rec["slots"].append(valid.sum(1))
    rec["oos"].append(oos.sum(1))
    rec["new"].append(new.sum(1))
    rec["clicks"].append(clk.sum(1))
    rec["bag_fail"].append(bag_fail)
    rec["bag_add"].append(bag_add)
    rec["orders"].append(orders)
    rec["gross"].append(gross)
    rec["net"].append(net)
    rec["est_net"].append(est)
    rec["returns"].append(rets)
    rec["search"].append(s.search[sel])
    rec["credit_a"].append((clk & (team == 1)).sum(1))
    rec["credit_b"].append((clk & (team == 2)).sum(1))
    rec["customer"].append(c)
    if logs is not None:
        ctrl = out["arm"] == 0
        logs["raw"].append(out["raws"][ctrl])
        logs["clicks"].append(clk[ctrl])
        logs["valid"].append(valid[ctrl])
    return np.array(bag_items, np.int64), np.array(order_items, np.int64)
