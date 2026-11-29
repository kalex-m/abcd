"""Phase 1 screen v2: SEC EDGAR XBRL fundamentals + batched yFinance price history.
Replaces the per-company yfinance .info calls (Yahoo blocked that endpoint for this IP).

For every ticker in universe_raw.json:
  - price signals (1y vol, drawdown, return, range position, vs 200d) from yf.download in chunks
  - fundamentals from data.sec.gov companyfacts (US filers); foreign filers keep whatever XBRL they have
Writes universe/cache2/<TICKER>.json in the same signals schema score.py expects.
Not cached: raw companyfacts (too large). Rate limit 0.15 s between SEC calls, required User-Agent from config.json.
"""
import json, math, sys, time, threading, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import yfinance as yf

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "scripts" / "lib"))
import edgar  # noqa: E402

MCAP = json.loads((ROOT / "mcap.json").read_text()) if (ROOT / "mcap.json").exists() else {}
C2 = ROOT / "cache2"
C2.mkdir(exist_ok=True)
RF = 0.0485
SEC_LOCK, LAST = threading.Lock(), [0.0]


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def div(a, b):
    return None if a is None or b in (None, 0) else a / b


def sec_get(url):
    import urllib.request, gzip
    with SEC_LOCK:
        w = 0.15 - (time.time() - LAST[0])
        if w > 0:
            time.sleep(w)
        LAST[0] = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": edgar._ua(), "Accept-Encoding": "gzip"})
    for a in range(3):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                d = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    d = gzip.decompress(d)
            return json.loads(d)
        except Exception:
            time.sleep(2 * (a + 1))
    return None


TAGS = {
    "rev": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet", "RevenuesNetOfInterestExpense"],
    "gp": ["GrossProfit"], "oi": ["OperatingIncomeLoss"], "ni": ["NetIncomeLoss", "ProfitLoss"],
    "int": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"],
    "da": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "DepreciationAmortizationAndAccretionNet"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "sbc": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
    "shs": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
}
INST = {
    "assets": ["Assets"], "liab": ["Liabilities"], "ca": ["AssetsCurrent"], "cl": ["LiabilitiesCurrent"],
    "re": ["RetainedEarningsAccumulatedDeficit"], "eq": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "ltd": ["LongTermDebtNoncurrent", "LongTermDebt"], "std": ["LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "gw": ["Goodwill"],
}


def series(facts, cands, unit="USD"):
    best = None
    for tag in cands:
        s = edgar.annual_series(facts, tag, unit)
        if s and (best is None or max(s) > max(best)):
            best = s
    return best or {}


def at(s, i):
    ks = sorted(s)
    return s[ks[-1 - i]][0] if len(ks) > i else None


def fund(t):
    try:
        cik = edgar.cik_for(t)
    except Exception:
        return None
    facts = sec_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")
    if not facts:
        return {"error": "no companyfacts", "cik": cik}
    F = {k: series(facts, v) for k, v in TAGS.items()}
    I = {k: series(facts, v) for k, v in INST.items()}
    if not F["shs"]:
        F["shs"] = series(facts, TAGS["shs"], "shares")
    sh_out = None
    try:
        sh_out = max(facts["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"]["shares"], key=lambda x: x["end"])["val"]
    except Exception:
        pass
    ends = sorted(F["rev"] or F["oi"] or F["ni"] or I["assets"])
    return {"cik": cik, "name": facts.get("entityName"), "fy_end": ends[-1] if ends else None, "shares_out": sh_out,
            "F": {k: [at(v, i) for i in range(4)] for k, v in F.items()}, "I": {k: [at(v, i) for i in range(2)] for k, v in I.items()}}


def build(t, x, px):
    sig = {k: None for k in ("rev_cagr_3y", "rev_growth_1y", "gross_margin", "op_margin", "op_margin_chg_3y", "net_margin", "capex_to_rev", "fcf_margin", "fcf_conversion", "roe", "roa",
                              "net_debt_to_ebitda", "interest_coverage", "debt_to_equity", "current_ratio", "cash_to_st_debt", "goodwill_to_assets", "sbc_to_rev", "share_count_chg_3y",
                              "payout_ratio", "altman_z2", "merton_dd", "merton_pd_1y", "piotroski_6", "equity_vol_1y", "max_drawdown_1y", "return_1y", "range_pos_1y", "vs_200dma",
                              "beta", "short_pct_float", "insider_pct", "institution_pct", "iss_audit_risk", "iss_board_risk", "iss_comp_risk", "iss_shareholder_rights_risk",
                              "iss_overall_risk", "pe_trailing", "pe_forward", "pb", "ev_to_ebitda", "fcf_yield", "dividend_yield", "employees")}
    out = {"ticker": t, "source": "SEC EDGAR XBRL + yfinance prices", "as_of": dt.date.today().isoformat(), "errors": [], "signals": sig}
    vol = None
    if px is not None and len(px.dropna()) > 60:
        c = px.dropna()
        r = np.log(c / c.shift(1)).dropna()
        vol = float(r.std() * math.sqrt(252))
        sig.update(equity_vol_1y=vol, max_drawdown_1y=float((c / c.cummax() - 1).min()), return_1y=float(c.iloc[-1] / c.iloc[0] - 1),
                   range_pos_1y=float((c.iloc[-1] - c.min()) / (c.max() - c.min())) if c.max() > c.min() else None,
                   vs_200dma=float(c.iloc[-1] / c.tail(200).mean() - 1) if len(c) >= 200 else None)
        out["last_close"], out["last_date"] = float(c.iloc[-1]), str(c.index[-1].date())
    out.update(is_financial=False, market_cap=None, name=None, country=None, business_summary="")
    if not x or "F" not in x:
        out["errors"].append((x or {}).get("error", "no CIK (not an SEC filer)"))
        out["n_signals_filled"] = sum(v is not None for v in sig.values())
        return out
    F, I = x["F"], x["I"]
    out.update(name=x["name"], cik=x["cik"], fy_end=x["fy_end"])
    rev0, rev1, rev3 = F["rev"][0], F["rev"][1], F["rev"][3]
    ebit0, ebit3, ni0, intx = F["oi"][0], F["oi"][3], F["ni"][0], F["int"][0]
    ocf, capex = F["ocf"][0], F["capex"][0]
    fcf = (ocf - abs(capex)) if ocf is not None and capex is not None else None
    ebitda = (ebit0 + F["da"][0]) if ebit0 is not None and F["da"][0] is not None else None
    ta, tl, ca, cl, re_, eq = I["assets"][0], I["liab"][0], I["ca"][0], I["cl"][0], I["re"][0], I["eq"][0]
    debt = (I["ltd"][0] or 0) + (I["std"][0] or 0) if (I["ltd"][0] is not None or I["std"][0] is not None) else None
    cash, gw = I["cash"][0], I["gw"][0]
    price, sh = out.get("last_close"), x["shares_out"]
    mcap = price * sh if price and sh else None
    mc = MCAP.get(t)
    if mc and mc.get("mcap"):
        mcap, out["mcap_source"] = float(mc["mcap"]), "yfinance fast_info"
    else:
        out["mcap_source"] = "price x XBRL dei shares (single-class, may under-count)"
    out["market_cap"] = mcap
    fin = tl is not None and ta is not None and ca is None and cl is None  # unclassified balance sheet -> bank/insurer style
    out["is_financial"] = bool(fin)
    sig.update(rev_cagr_3y=((rev0 / rev3) ** (1 / 3) - 1) if rev0 and rev3 and rev0 > 0 and rev3 > 0 else None,
               rev_growth_1y=(rev0 / rev1 - 1) if rev0 and rev1 else None, gross_margin=div(F["gp"][0], rev0), op_margin=div(ebit0, rev0),
               op_margin_chg_3y=(div(ebit0, rev0) - div(ebit3, F["rev"][3])) if div(ebit0, rev0) is not None and div(ebit3, F["rev"][3]) is not None else None,
               net_margin=div(ni0, rev0), capex_to_rev=div(abs(capex) if capex else None, rev0), fcf_margin=div(fcf, rev0),
               fcf_conversion=div(fcf, ni0) if ni0 and ni0 > 0 else None, roe=div(ni0, eq) if eq and eq > 0 else None, roa=div(ni0, ta),
               net_debt_to_ebitda=div(debt - cash, ebitda) if debt is not None and cash is not None and ebitda and ebitda > 0 else None,
               interest_coverage=div(ebit0, abs(intx)) if intx else None, debt_to_equity=div(debt, eq) if eq and eq > 0 else None,
               current_ratio=div(ca, cl), cash_to_st_debt=div(cash, I["std"][0]) if I["std"][0] else None, goodwill_to_assets=div(gw, ta),
               sbc_to_rev=div(F["sbc"][0], rev0), share_count_chg_3y=(F["shs"][0] / F["shs"][3] - 1) if F["shs"][0] and F["shs"][3] else None,
               pe_trailing=div(mcap, ni0) if ni0 and ni0 > 0 else None, pb=div(mcap, eq) if eq and eq > 0 else None,
               ev_to_ebitda=div(mcap + (debt or 0) - (cash or 0), ebitda) if mcap and ebitda and ebitda > 0 else None, fcf_yield=div(fcf, mcap))
    if not fin and all(v is not None for v in (ta, tl, ca, cl, re_, ebit0, eq)) and ta and tl:
        sig["altman_z2"] = 6.56 * (ca - cl) / ta + 3.26 * re_ / ta + 6.72 * ebit0 / ta + 1.05 * eq / tl
    if not fin and mcap and debt and vol:
        D, E = max(debt, 1.0), mcap
        sv = E / (E + D) * vol + D / (E + D) * (0.05 + 0.25 * vol)
        dd = (math.log((E + D) / D) + (RF - 0.5 * sv ** 2)) / sv
        sig["merton_dd"], sig["merton_pd_1y"] = dd, ncdf(-dd)
    f = sum([(ni0 or 0) > 0, (ocf or 0) > 0, ocf is not None and ni0 is not None and ocf > ni0, bool(rev0 and rev1 and rev0 > rev1),
             bool(F["shs"][0] and F["shs"][3] and F["shs"][0] <= F["shs"][3] * 1.02), bool(ebit0 and F["oi"][1] and div(ebit0, rev0) and div(F["oi"][1], rev1) and div(ebit0, rev0) >= div(F["oi"][1], rev1))])
    sig["piotroski_6"] = f
    out["n_signals_filled"] = sum(v is not None for v in sig.values())
    return out


if __name__ == "__main__":
    uni = json.loads((ROOT / "universe_raw.json").read_text())
    tickers = sorted({u["ticker"] for u in uni})
    t0 = time.time()
    pxs = {}
    for i in range(0, len(tickers), 100):
        ch = tickers[i:i + 100]
        for a in range(3):
            try:
                d = yf.download(ch, period="1y", auto_adjust=True, progress=False, threads=True)["Close"]
                if len(ch) == 1:
                    d = d.to_frame(ch[0]) if hasattr(d, "to_frame") else d
                for c in ch:
                    if c in d.columns:
                        pxs[c] = d[c]
                break
            except Exception as e:
                time.sleep(5)
    print("prices", len(pxs), "of", len(tickers), round(time.time() - t0), "s", flush=True)
    todo = [t for t in tickers if not (C2 / f"{t}.json").exists()]
    cnt = [0]

    def run(t):
        try:
            x = fund(t)
            o = build(t, x, pxs.get(t))
            (C2 / f"{t}.json.tmp").write_text(json.dumps(o, default=str))
            (C2 / f"{t}.json.tmp").replace(C2 / f"{t}.json")
        except Exception as e:
            return t, repr(e)[:80]
        cnt[0] += 1
        if cnt[0] % 50 == 0:
            print(time.strftime("%H:%M:%S"), "done", cnt[0], "of", len(todo), flush=True)
        return t, None
    with ThreadPoolExecutor(4) as ex:
        errs = [r for r in ex.map(run, todo) if r[1]]
    (ROOT / "screen2_errors.json").write_text(json.dumps(errs))
    print("finished; errors", len(errs), flush=True)
