"""Phase 1 scoring: peer benchmarks, credit-risk bucket (30+ signals), risk flags, opportunity flags.

Reads universe/cache/*.json + universe/universe_raw.json. Writes universe/scored.json.
The credit score is an UNCALIBRATED HEURISTIC for ranking within this universe, not a rating or a forecast.
"""
import json, math, statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parent
uni = json.loads((ROOT / "universe_raw.json").read_text())
rec = {}
for f in (ROOT / "cache").glob("*.json"):          # yfinance records (391 good ones kept before the block)
    o = json.loads(f.read_text())
    if o["n_signals_filled"] >= 25:
        o["source"] = "yfinance"
        rec[o["ticker"]] = o
for f in (ROOT / "cache2").glob("*.json"):         # SEC EDGAR + prices, preferred
    o = json.loads(f.read_text())
    if o["n_signals_filled"] >= 15 or o["ticker"] not in rec:
        if o["n_signals_filled"] >= 8:
            rec[o["ticker"]] = o
by_ind = {}
for u in uni:
    if u["ticker"] in rec:
        by_ind.setdefault(u["industry"], []).append(u["ticker"])


def pct(vals, v, higher_better=True):
    xs = [x for x in vals if x is not None]
    if v is None or len(xs) < 4:
        return None
    r = sum(1 for x in xs if x < v) / len(xs)
    return r if higher_better else 1 - r


def zscore_pd(z):
    if z is None:
        return None
    return 0.002 if z > 2.6 else (0.02 if z > 1.1 else 0.10)


def credit(o):
    s, fin = o["signals"], o["is_financial"]
    pts, n = 0.0, 0   # 0 = strongest, 100 = weakest
    def add(cond_weak, w):
        nonlocal pts, n
        if cond_weak is None:
            return
        pts += w * (1 if cond_weak else 0); n += w
    if not fin:
        z = s["altman_z2"]; add(None if z is None else z < 1.1, 18); add(None if z is None else 1.1 <= z < 2.6, 9)
        add(None if s["merton_pd_1y"] is None else s["merton_pd_1y"] > 0.05, 14)
        add(None if s["interest_coverage"] is None else s["interest_coverage"] < 2, 12)
        add(None if s["net_debt_to_ebitda"] is None else s["net_debt_to_ebitda"] > 4, 10)
        add(None if s["current_ratio"] is None else s["current_ratio"] < 1, 6)
        add(None if s["fcf_margin"] is None else s["fcf_margin"] < 0, 10)
        add(None if s["cash_to_st_debt"] is None else s["cash_to_st_debt"] < 0.5, 5)
        add(None if s["goodwill_to_assets"] is None else s["goodwill_to_assets"] > 0.4, 4)
    add(None if s["max_drawdown_1y"] is None else s["max_drawdown_1y"] < -0.45, 6)
    add(None if s["equity_vol_1y"] is None else s["equity_vol_1y"] > 0.6, 6)
    add(None if s["piotroski_6"] is None else s["piotroski_6"] <= 2, 6)
    add(None if s["share_count_chg_3y"] is None else s["share_count_chg_3y"] > 0.10, 4)
    add(None if s["op_margin_chg_3y"] is None else s["op_margin_chg_3y"] < -0.05, 4)
    add(None if s["roe"] is None else s["roe"] < 0, 6)
    score = None if n < 20 else round(100 * pts / n, 1)
    pd_m, pd_z = s.get("merton_pd_1y"), zscore_pd(s.get("altman_z2"))
    pds = [p for p in (pd_m, pd_z) if p is not None]
    pd_est = round(sum(pds) / len(pds), 4) if pds else None
    bucket = None if score is None else (1 if score < 12 else 2 if score < 25 else 3 if score < 40 else 4 if score < 60 else 5)
    return score, bucket, pd_est


def flags(o):
    s, f, g = o["signals"], [], []
    def has(k): return s.get(k) is not None
    if has("altman_z2") and s["altman_z2"] < 1.1 and not o["is_financial"]: f.append("Altman Z'' distress zone")
    if has("interest_coverage") and s["interest_coverage"] < 2: f.append("interest cover below 0x (operating loss)" if s["interest_coverage"] < 0 else f"interest cover {s['interest_coverage']:.1f}x")
    import datetime as _d
    fe = o.get("fy_end")
    if fe and (_d.date(2026, 11, 29) - _d.date.fromisoformat(fe)).days > 460: f.append(f"latest annual XBRL is old (FY end {fe}): late or missing filings")
    if has("net_debt_to_ebitda") and s["net_debt_to_ebitda"] > 4: f.append(f"net debt {s['net_debt_to_ebitda']:.1f}x EBITDA")
    if has("fcf_margin") and s["fcf_margin"] < 0: f.append("negative free cash flow")
    if has("max_drawdown_1y") and s["max_drawdown_1y"] < -0.45: f.append(f"1y drawdown {s['max_drawdown_1y']:.0%}")
    if has("share_count_chg_3y") and 0.10 < s["share_count_chg_3y"] <= 1.0: f.append(f"share count +{s['share_count_chg_3y']:.0%} in 3y")
    if has("share_count_chg_3y") and s["share_count_chg_3y"] > 1.0: f.append("share count more than doubled (likely a split not adjusted in XBRL: verify)")
    if has("short_pct_float") and s["short_pct_float"] > 0.10: f.append(f"short interest {s['short_pct_float']:.0%} of float")
    if has("iss_overall_risk") and s["iss_overall_risk"] >= 8: f.append(f"governance risk {int(s['iss_overall_risk'])}/10")
    if has("goodwill_to_assets") and s["goodwill_to_assets"] > 0.4: f.append(f"goodwill {s['goodwill_to_assets']:.0%} of assets")
    if has("op_margin_chg_3y") and s["op_margin_chg_3y"] < -0.05: f.append(f"op margin {s['op_margin_chg_3y']*100:+.0f} pts in 3y")
    if o.get("country") and o["country"] not in ("United States",): f.append(f"foreign filer ({o['country']})")
    if has("fcf_yield") and s["fcf_yield"] > 0.08 and has("piotroski_6") and s["piotroski_6"] >= 4: g.append(f"FCF yield {s['fcf_yield']:.0%} with solid fundamentals")
    if has("rev_cagr_3y") and s["rev_cagr_3y"] > 0.15 and has("op_margin") and s["op_margin"] > 0.15: g.append(f"growing {s['rev_cagr_3y']:.0%}/yr at {s['op_margin']:.0%} op margin")
    if has("range_pos_1y") and s["range_pos_1y"] < 0.2 and has("piotroski_6") and s["piotroski_6"] >= 4 and has("return_1y"): g.append("near 1y low with intact fundamentals")
    return f, g


out = []
for ind, ts in by_ind.items():
    metrics = {k: [rec[t]["signals"].get(k) for t in ts] for k in ("op_margin", "rev_cagr_3y", "fcf_margin", "roe", "ev_to_ebitda", "pe_forward", "net_debt_to_ebitda")}
    for t in ts:
        o = rec[t]; s = o["signals"]
        score, bucket, pd_est = credit(o)
        fl, gl = flags(o)
        rk = next(u["rank"] for u in uni if u["ticker"] == t)
        ind_row = next(u for u in uni if u["ticker"] == t)
        out.append({"ticker": t, "name": o["name"] or ind_row["name"], "sector": ind_row["sector"], "industry": ind, "industry_name": ind_row["industry_name"], "rank": rk,
                    "country": o.get("country"), "mcap": o.get("market_cap"), "is_financial": o["is_financial"], "price": o.get("last_close"), "price_date": o.get("last_date"),
                    "sig": s, "credit_score": score, "credit_bucket": bucket, "pd_est": pd_est, "risk_flags": fl, "opportunity_flags": gl,
                    "peer_pct": {"op_margin": pct(metrics["op_margin"], s["op_margin"]), "growth": pct(metrics["rev_cagr_3y"], s["rev_cagr_3y"]),
                                 "fcf_margin": pct(metrics["fcf_margin"], s["fcf_margin"]), "roe": pct(metrics["roe"], s["roe"]),
                                 "ev_ebitda_cheapness": pct(metrics["ev_to_ebitda"], s["ev_to_ebitda"], higher_better=False),
                                 "leverage_low": pct(metrics["net_debt_to_ebitda"], s["net_debt_to_ebitda"], higher_better=False)},
                    "n_signals": o["n_signals_filled"], "fy_end": o.get("fy_end"), "stale": bool(o.get("fy_end") and (__import__("datetime").date(2026,11,29)-__import__("datetime").date.fromisoformat(o["fy_end"])).days>460), "data_source": o.get("source"), "summary": o["business_summary"]})
(ROOT / "scored.json").write_text(json.dumps(out, default=str))
print("scored", len(out), "of", len(uni), "universe rows; industries", len(by_ind))
