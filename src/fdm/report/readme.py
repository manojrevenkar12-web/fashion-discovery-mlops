"""README.md and docs/charts are generated from results/ by `fdm readme`; never edit them by hand."""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from fdm.evals.claims import evaluate

DESIGN = {"precompute": "Nightly batch carousels (status quo)", "nightly": "Nightly index, real-time ranking",
          "nightly_stock": "Nightly index + stock filter (any size)", "streaming": "Streaming upserts + size-aware stock (this repo)"}
COLOUR = {"precompute": "#9aa3b0", "nightly": "#7fa3d6", "nightly_stock": "#5f86c2", "streaming": "#27477d"}
PATH = {"offline_only": "Ship on offline metrics", "ab_conversion": "Two-week A/B on conversion", "platform": "Release ladder (this repo)"}
CAND = {"cand_trend": "chases popular and hot items", "cand_skew": "the better model, with prices in pence at serving",
        "cand_better": "leans on taste, avoids likely returns"}
POLICY = {"static_normal": "Fixed fleet sized for a normal evening", "static_peak": "Fixed fleet sized for the peak, all week",
          "hpa": "Autoscaling on CPU", "hpa_prescale": "Autoscaling + scheduled floors for known spikes",
          "hpa_prescale_shed": "… + shed overflow to precomputed carousels (this repo)"}
INK, MUTED, GRID, BAND = "#15181d", "#5b6472", "#dde1e7", "#f6ecd9"


def pct(x: float, d: int = 0) -> str:
    return f"{100 * x:.{d}f}%"


def sgn(x: float, d: int = 1) -> str:
    return f"{x:+.{d}f}"


def _lines_svg(title: str, series: list[tuple[str, str, list]], xlab, fmt, bands=(), y0=None) -> str:
    w, h, L, R, T, B = 880, 300, 60, 20, 46, 36
    n = max(len(s[2]) for s in series)
    vals = [v for s in series for v in s[2] if v is not None]
    lo = min(vals) if y0 is None else y0
    hi = max(vals)
    hi += (hi - lo) * 0.08 or 1
    x = lambda i: L + i / max(1, n - 1) * (w - L - R)
    y = lambda v: T + (1 - (v - lo) / (hi - lo)) * (h - T - B)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" font-family="Helvetica Neue,Arial,sans-serif" font-size="11">',
           f'<rect width="{w}" height="{h}" fill="#ffffff"/>', f'<text x="0" y="16" fill="{INK}" font-size="14" font-weight="700">{title}</text>']
    for a, b, lab in bands:
        out.append(f'<rect x="{x(a):.1f}" y="{T}" width="{x(b) - x(a):.1f}" height="{h - T - B}" fill="{BAND}"/>')
        out.append(f'<text x="{x(a) + 4:.1f}" y="{T + 12}" fill="{MUTED}">{lab}</text>')
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        out.append(f'<line x1="{L}" x2="{w - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{GRID}"/>')
        out.append(f'<text x="{L - 8}" y="{y(v) + 4:.1f}" fill="{MUTED}" text-anchor="end">{fmt(v)}</text>')
    step = max(1, n // 8)
    for i in range(0, n, step):
        out.append(f'<text x="{x(i):.1f}" y="{h - 12}" fill="{MUTED}" text-anchor="middle">{xlab(i)}</text>')
    lx = L
    for name, col, vs in series:
        pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(vs) if v is not None)
        out.append(f'<polyline fill="none" stroke="{col}" stroke-width="2" points="{pts}"/>')
        out.append(f'<rect x="{lx}" y="27" width="14" height="3" fill="{col}"/><text x="{lx + 19}" y="32" fill="{INK}">{name}</text>')
        lx += 30 + 6.2 * len(name)
    out.append("</svg>")
    return "\n".join(out)


def _bars_svg(res: dict) -> str:
    rel = res["release"]
    rows = [(PATH[p], rel["net_vs_prod_total_per_1k"][p]) for p in PATH]
    w, h, L = 880, 170, 300
    lo = min(0, min(v for _, v in rows)) * 1.15
    hi = max(1, max(v for _, v in rows)) * 1.15 + 5
    x = lambda v: L + (v - lo) / (hi - lo) * (w - L - 70)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" font-family="Helvetica Neue,Arial,sans-serif" font-size="12">',
           f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
           f'<text x="0" y="16" fill="{INK}" font-size="14" font-weight="700">Three candidate models, three ways to decide: £ per 1,000 sessions vs production, after returns</text>',
           f'<line x1="{x(0):.1f}" x2="{x(0):.1f}" y1="34" y2="{h - 10}" stroke="{MUTED}"/>']
    for i, (lab, v) in enumerate(rows):
        yy = 44 + i * 40
        col = "#27477d" if v >= 0 else "#b4362b"
        a, b = sorted([x(0), x(v)])
        out.append(f'<text x="{L - 10}" y="{yy + 15}" fill="{INK}" text-anchor="end">{lab}</text>')
        out.append(f'<rect x="{a:.1f}" y="{yy}" width="{max(2, b - a):.1f}" height="22" rx="3" fill="{col}"/>')
        tx = b + 6 if v >= 0 else a - 6
        out.append(f'<text x="{tx:.1f}" y="{yy + 15}" fill="{INK}" text-anchor="{"start" if v >= 0 else "end"}">{sgn(v)}</text>')
    out.append("</svg>")
    return "\n".join(out)


def _design_table(res: dict) -> str:
    d = res["designs"]
    rows = ["| Design | Sold-out sizes shown | Failed bag adds / 1k sessions | Orders / 1k | Returned | £ / 1k after returns | New items seen on day one | Impressions per new item, day one |",
            "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for k, n in DESIGN.items():
        x = d[k]
        b = "**" if k == "streaming" else ""
        rows.append(f"| {b}{n}{b} | {pct(x['oos_slot_share'], 1)} | {x['bag_fail_per_1k']:.1f} | {x['orders_per_1k']:.0f} | {pct(x['return_rate'])} | "
                    f"{b}{x['net_per_1k']:.0f}{b} | {pct(x['new_items_shown_24h'])} | {x['new_item_impressions_24h']:.1f} |")
    return "\n".join(rows)


def _stage_cell(st: dict, s: str) -> str:
    v = st[s]
    mark = "✅" if v["pass"] else "⛔"
    if s == "offline":
        return f"{mark} NDCG {sgn(100 * v['gain'])}%"
    if s == "shadow":
        return f"{mark} " + ("features match" if v["pass"] else f"{pct(v['mismatch'][v['worst']])} of {v['worst'].replace('_', ' ')} differ")
    if s == "interleave":
        return f"{mark} preferred {pct(v['cand_preference'])}"
    d, lo, _ = v["est_net_diff"]
    return f"{mark} {sgn(100 * d)}p/session (low {sgn(100 * lo)}p)"


def _release_tables(res: dict) -> str:
    rel = res["release"]
    a = ["| Candidate | Truth if shipped (£ / 1k) | Offline | Shadow (skew) | Interleaving | Canary (after predicted returns) | Conversion A/B |",
         "|---|---:|---|---|---|---|---|"]
    for c, v in rel["candidates"].items():
        st = v["stages"]
        o = v["oracle_net_vs_prod"]
        ab = st["ab"]
        a.append(f"| `{c}`: {CAND[c]} | {sgn(o['diff_per_1k'])} ({o['lo']} to {o['hi']}) | " + " | ".join(_stage_cell(st, s) for s in ("offline", "shadow", "interleave", "canary"))
                 + f" | {'ships' if ab['ship'] else 'no'}: orders {sgn(1000 * ab['orders_diff'][0])} / 1k |")
    b = ["| How the team decides | Right calls | Sessions shown a model that should not ship | £ / 1k vs production, all three candidates |", "|---|---:|---:|---:|"]
    for p, n in PATH.items():
        bb = "**" if p == "platform" else ""
        b.append(f"| {bb}{n}{bb} | {rel['right_calls'][p]} of 3 | {rel['exposed_to_wrong_model'][p]:,} | {bb}{sgn(rel['net_vs_prod_total_per_1k'][p])}{bb} |")
    return "\n".join(a) + "\n\n" + "\n".join(b)


def _capacity_table(res: dict) -> str:
    c = res["capacity"]
    rows = ["| Fleet policy | Minutes over the 120 ms p99 SLO | Requests failed | Served the fallback carousel | Fleet cost, 8 days |", "|---|---:|---:|---:|---:|"]
    for p, n in POLICY.items():
        x = c[p]
        b = "**" if p == "hpa_prescale_shed" else ""
        rows.append(f"| {b}{n}{b} | {x['minutes_over_slo']:,} | {x['requests_failed']:,} | {x['requests_fallback']:,} | £{x['cost_gbp']:,} |")
    return "\n".join(rows)


def _claims_table(dev: dict, held: dict | None, claims: list[dict]) -> str:
    d = {r["id"]: r for r in evaluate(dev, claims)}
    h = {r["id"]: r for r in evaluate(held, claims)} if held else {}
    rows = ["| Claim | Check | Dev | Held-out |", "|---|---|---:|---:|"]
    for c in claims:
        hv = h.get(c["id"])
        hs = (("✅ " if hv["holds"] else "❌ ") + f"{hv['lhs']:.4g}") if hv else "not run"
        rows.append(f"| {c['says']} | `{c['check']}` | {d[c['id']]['lhs']:.4g} | {hs} |")
    return "\n".join(rows)


def tokens(res: dict, dev: dict, held: dict | None, claims: list[dict], lock: str) -> dict:
    d, rel, inc, c = res["designs"], res["release"], res["incident"], res["capacity"]
    s, n, p = d["streaming"], d["nightly"], d["precompute"]
    hc = evaluate(held, claims) if held else None
    lt = (res.get("loadtest") or {}).get("runs") or []
    w = res["world"]
    na, sa = inc["no_alert"], inc["slo_alert"]
    return {
        "split": "held-out" if held else "dev",
        "claims_line": (f"{sum(x['holds'] for x in hc)} of {len(hc)} pre-registered claims held on the held-out world"
                        if hc else f"The {len(claims)} pre-registered claims have not been checked on the held-out world yet"),
        "lock": lock,
        "sessions": f"{w['sessions']:,}", "days": str(w["days"]), "items_start": f"{w['items_start']:,}", "new_items": f"{w['new_items']:,}",
        "customers": f"{w['customers']:,}",
        "oos_n": pct(n["oos_slot_share"]), "oos_s": pct(s["oos_slot_share"], 1), "oos_p": pct(p["oos_slot_share"]),
        "fail_n": f"{n['bag_fail_per_1k']:.0f}", "fail_s": f"{s['bag_fail_per_1k']:.1f}",
        "net_n": f"{n['net_per_1k']:.0f}", "net_s": f"{s['net_per_1k']:.0f}", "net_p": f"{p['net_per_1k']:.0f}",
        "gain_n": sgn(d["paired"]["streaming_vs_nightly"]["diff_per_1k"]), "gain_n_ci": f"{d['paired']['streaming_vs_nightly']['lo']} to {d['paired']['streaming_vs_nightly']['hi']}",
        "gain_n_rel": pct(d["paired"]["streaming_vs_nightly"]["diff_per_1k"] / n["net_per_1k"]),
        "gain_p_rel": pct(d["paired"]["streaming_vs_precompute"]["diff_per_1k"] / p["net_per_1k"]),
        "new_s": f"{s['new_item_impressions_24h']:.0f}", "new_n": f"{n['new_item_impressions_24h']:.0f}",
        "right_platform": str(rel["right_calls"]["platform"]), "right_ab": str(rel["right_calls"]["ab_conversion"]), "right_off": str(rel["right_calls"]["offline_only"]),
        "exp_ab": f"{rel['exposed_to_wrong_model']['ab_conversion']:,}", "exp_off": f"{rel['exposed_to_wrong_model']['offline_only']:,}",
        "exp_pl": f"{rel['exposed_to_wrong_model']['platform']:,}",
        "trend_orders": sgn(1000 * rel["candidates"]["cand_trend"]["stages"]["ab"]["orders_diff"][0]),
        "trend_truth": sgn(rel["candidates"]["cand_trend"]["oracle_net_vs_prod"]["diff_per_1k"]),
        "skew_truth": sgn(rel["candidates"]["cand_skew"]["oracle_net_vs_prod"]["diff_per_1k"]),
        "better_truth": sgn(rel["candidates"]["cand_better"]["oracle_net_vs_prod"]["diff_per_1k"]),
        "na_hours": str(na["hours_stale"]), "na_lag_h": f"{na['max_lag_minutes'] / 60:.0f}", "na_fail": f"{na['vs_clean']['failed_bag_adds_extra']:,}",
        "na_orders": f"{na['vs_clean']['orders_lost']:,}", "na_budget": f"{na['freshness_budget_used']:.1f}",
        "sa_detect": str(sa.get("detected_after_hours", "–")), "sa_fail": f"{sa['vs_clean']['failed_bag_adds_extra']:,}", "sa_budget": f"{sa['freshness_budget_used']:.1f}",
        "brand_lag": f"{inc['brand_key']['max_lag_minutes']:.0f}", "item_lag": f"{inc['brand_key']['item_key_max_lag_minutes']:.0f}",
        "brand_hours": str(inc["brand_key"]["hours_over_slo"]),
        "service_ms": f"{c['service_ms']}", "peak_rps": f"{c['static_peak']['peak_rps']:,}",
        "hpa_min": f"{c['hpa']['minutes_over_slo']}", "hpa_fail": f"{c['hpa']['requests_failed']:,}", "shed_min": f"{c['hpa_prescale_shed']['minutes_over_slo']}",
        "shed_cost": f"£{c['hpa_prescale_shed']['cost_gbp']:,}", "peak_cost": f"£{c['static_peak']['cost_gbp']:,}", "hpa_cost": f"£{c['hpa']['cost_gbp']:,}",
        "static_fail": pct(c["static_normal"]["error_share"]),
        "lt_small": f"{lt[0]['cpu_ms_per_request']:.1f}" if lt else "–", "lt_full": f"{lt[-1]['cpu_ms_per_request']:.1f}" if lt else "–",
        "lt_p99": f"{lt[0]['p99_ms']:.1f}" if lt else "–",
        "seconds": f"{res['seconds']:.0f}",
        "design_table": _design_table(res), "release_tables": _release_tables(res), "capacity_table": _capacity_table(res),
        "claims_table": _claims_table(dev, held, claims),
    }


def render(root: Path) -> None:
    rd = root / "results"
    dev = json.loads((rd / "dev.json").read_text())
    held = json.loads((rd / "heldout.json").read_text()) if (rd / "heldout.json").exists() else None
    res = held or dev
    claims = yaml.safe_load((root / "configs" / "claims.yml").read_text())["claims"]
    lock = (rd / "heldout.lock").read_text().strip().replace("\n", "; ") if (rd / "heldout.lock").exists() else "not run yet"
    charts = root / "docs" / "charts"
    charts.mkdir(parents=True, exist_ok=True)
    pk = res["world"]["peak_days"]
    (charts / "designs.svg").write_text(_lines_svg(
        "£ per 1,000 sessions after returns, by day", [(DESIGN[k].split(" (")[0], COLOUR[k], res["designs"][k]["net_per_1k_by_day"]) for k in DESIGN],
        lambda i: f"day {i}", lambda v: f"£{v:.0f}", [(pk[0], pk[-1] + 1, "Black Friday to Cyber Monday")]) + "\n")
    (charts / "releases.svg").write_text(_bars_svg(res) + "\n")
    inc = res["incident"]
    d0 = inc["window_days"][0]
    (charts / "incident.svg").write_text(_lines_svg(
        "Stock stream lag after the consumer crash-loops (minutes, per hour)",
        [("No alert", "#b4362b", inc["no_alert"]["lag_minutes_hourly"]), ("Freshness SLO page + runbook", "#27477d", inc["slo_alert"]["lag_minutes_hourly"])],
        lambda i: f"day {d0 + i // 24}", lambda v: f"{v:.0f}", y0=0) + "\n")
    c = res["capacity"]
    (charts / "capacity.svg").write_text(_lines_svg(
        "Worst p99 latency each hour through the peak (ms)",
        [("Autoscaling on CPU", "#7fa3d6", c["hpa"]["p99_ms_series_hourly"]), ("+ scheduled floors + shedding", "#27477d", c["hpa_prescale_shed"]["p99_ms_series_hourly"])],
        lambda i: f"day {c['days'][0] + i // 24}", lambda v: f"{v:.0f}", y0=0) + "\n")
    t = tokens(res, dev, held, claims, lock)
    text = (root / "docs" / "README.template.md").read_text()
    text = re.sub(r"\{\{(\w+)\}\}", lambda m: t[m.group(1)], text)
    (root / "README.md").write_text("<!-- generated by `fdm readme` from results/; edit docs/README.template.md instead -->\n" + text)
