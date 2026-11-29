"""Phase 1 quantitative screen for the whole universe (resumable, cached per ticker).

Sources: yFinance only here (statements, info, 1y prices). EDGAR XBRL facts are added in Phase 2 for US filers.
Output: universe/cache/<TICKER>.json  (one file per company, 40+ signals)
Usage:  python3 universe/screen.py [--workers 8] [--limit N]
Never uses FMP. Every value carries the source label 'yfinance' and the run date in the cache file.
"""
import json, math, sys, time, threading, datetime as dt
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import yfinance as yf

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache"
CACHE.mkdir(exist_ok=True)
RF = 0.0485  # 10y Treasury proxy (4.85% on 2026-11-25)
LOCK = threading.Lock()
DONE = [0]


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def g(df, row, i=0):
    try:
        if df is None or df.empty or row not in df.index:
            return None
        v = df.loc[row].iloc[i]
        return None if v != v else float(v)
    except Exception:
        return None


def div(a, b):
    return None if a is None or b in (None, 0) else a / b


def cagr(a, b, years):
    if a is None or b is None or a <= 0 or b <= 0:
        return None
    return (a / b) ** (1 / years) - 1


def screen(t):
    out = {"ticker": t, "source": "yfinance", "as_of": dt.date.today().isoformat(), "errors": []}
    tk = yf.Ticker(t)
    info = {}
    for a in range(3):
        try:
            info = tk.info or {}
            break
        except Exception as e:
            time.sleep(2 * (a + 1))
            out["errors"].append("info:" + repr(e)[:60])
    inc = bal = cf = None
    for nm in ("income_stmt", "balance_sheet", "cashflow"):
        for a in range(3):
            try:
                df = getattr(tk, nm)
                if nm == "income_stmt":
                    inc = df
                elif nm == "balance_sheet":
                    bal = df
                else:
                    cf = df
                break
            except Exception as e:
                time.sleep(2 * (a + 1))
                out["errors"].append(nm + ":" + repr(e)[:60])
    px = None
    for a in range(3):
        try:
            px = tk.history(period="1y", auto_adjust=True)
            break
        except Exception as e:
            time.sleep(2 * (a + 1))
            out["errors"].append("hist:" + repr(e)[:60])

    if not info or len(info) < 8:
        raise RuntimeError("empty info (throttled?)")
    sector = info.get("sector")
    fin = sector == "Financial Services" or (info.get("industry") or "").lower().startswith(("bank", "insurance", "asset man", "capital mark", "credit serv", "mortgage"))
    rev0, rev1, rev3 = g(inc, "Total Revenue", 0), g(inc, "Total Revenue", 1), g(inc, "Total Revenue", 3)
    gp0, ebit0, ebit3 = g(inc, "Gross Profit", 0), g(inc, "Operating Income", 0), g(inc, "Operating Income", 3)
    ni0, intexp0, ebitda0 = g(inc, "Net Income", 0), g(inc, "Interest Expense", 0), g(inc, "EBITDA", 0)
    sh0, sh3 = g(inc, "Diluted Average Shares", 0), g(inc, "Diluted Average Shares", 3)
    ta, tl = g(bal, "Total Assets", 0), g(bal, "Total Liabilities Net Minority Interest", 0)
    ca, cl = g(bal, "Current Assets", 0), g(bal, "Current Liabilities", 0)
    re_, eq = g(bal, "Retained Earnings", 0), g(bal, "Stockholders Equity", 0)
    debt, cash = g(bal, "Total Debt", 0), g(bal, "Cash And Cash Equivalents", 0)
    std = g(bal, "Current Debt", 0)
    gw = g(bal, "Goodwill", 0)
    ocf, capex, fcf = g(cf, "Operating Cash Flow", 0), g(cf, "Capital Expenditure", 0), g(cf, "Free Cash Flow", 0)
    sbc = g(cf, "Stock Based Compensation", 0)
    mcap = info.get("marketCap")

    # price risk
    vol = dd1 = ret1 = rng = vs200 = None
    if px is not None and len(px) > 60:
        c = px["Close"].dropna()
        r = np.log(c / c.shift(1)).dropna()
        vol = float(r.std() * math.sqrt(252))
        dd1 = float((c / c.cummax() - 1).min())
        ret1 = float(c.iloc[-1] / c.iloc[0] - 1)
        rng = float((c.iloc[-1] - c.min()) / (c.max() - c.min())) if c.max() > c.min() else None
        vs200 = float(c.iloc[-1] / c.tail(200).mean() - 1) if len(c) >= 200 else None
        out["last_close"] = float(c.iloc[-1])
        out["last_date"] = str(c.index[-1].date())

    # Altman Z'' (non-financials)
    z = None
    if not fin and all(x is not None for x in (ta, tl, ca, cl, re_, ebit0, eq)) and ta and tl:
        z = 6.56 * (ca - cl) / ta + 3.26 * re_ / ta + 6.72 * ebit0 / ta + 1.05 * eq / tl
    # naive Merton distance to default (Bharath-Shumway), non-financials
    dd, pd_m = None, None
    if not fin and mcap and debt and vol:
        D = max(debt, 1.0)
        E = mcap
        sv = E / (E + D) * vol + D / (E + D) * (0.05 + 0.25 * vol)
        V = E + D
        dd = (math.log(V / D) + (RF - 0.5 * sv ** 2)) / sv
        pd_m = ncdf(-dd)
    icov = div(ebit0, abs(intexp0)) if intexp0 else None

    # Piotroski-style count (0-6 available from 2 years of statements)
    f = 0
    f += 1 if (ni0 or 0) > 0 else 0
    f += 1 if (ocf or 0) > 0 else 0
    f += 1 if (ocf is not None and ni0 is not None and ocf > ni0) else 0
    f += 1 if (rev0 and rev1 and rev0 > rev1) else 0
    f += 1 if (sh0 and sh3 and sh0 <= sh3 * 1.02) else 0
    f += 1 if (g(bal, "Total Debt", 0) is not None and g(bal, "Total Debt", 1) is not None and g(bal, "Total Debt", 0) <= g(bal, "Total Debt", 1)) else 0

    sig = {
        "rev_cagr_3y": cagr(rev0, rev3, 3), "rev_growth_1y": (rev0 / rev1 - 1) if rev0 and rev1 else None,
        "gross_margin": div(gp0, rev0), "op_margin": div(ebit0, rev0),
        "op_margin_chg_3y": (div(ebit0, rev0) - div(ebit3, rev3)) if div(ebit0, rev0) is not None and div(ebit3, rev3) is not None else None,
        "net_margin": div(ni0, rev0), "capex_to_rev": div(abs(capex) if capex else None, rev0),
        "fcf_margin": div(fcf, rev0), "fcf_conversion": div(fcf, ni0) if ni0 and ni0 > 0 else None,
        "roe": info.get("returnOnEquity"), "roa": info.get("returnOnAssets"),
        "net_debt_to_ebitda": div((debt - cash) if debt is not None and cash is not None else None, ebitda0) if ebitda0 and ebitda0 > 0 else None,
        "interest_coverage": icov, "debt_to_equity": div(debt, eq), "current_ratio": div(ca, cl) if not fin else None,
        "cash_to_st_debt": div(cash, std) if std else None, "goodwill_to_assets": div(gw, ta),
        "sbc_to_rev": div(sbc, rev0), "share_count_chg_3y": (sh0 / sh3 - 1) if sh0 and sh3 else None,
        "payout_ratio": info.get("payoutRatio"), "altman_z2": z, "merton_dd": dd, "merton_pd_1y": pd_m,
        "piotroski_6": f, "equity_vol_1y": vol, "max_drawdown_1y": dd1, "return_1y": ret1,
        "range_pos_1y": rng, "vs_200dma": vs200, "beta": info.get("beta"), "short_pct_float": info.get("shortPercentOfFloat"),
        "insider_pct": info.get("heldPercentInsiders"), "institution_pct": info.get("heldPercentInstitutions"),
        "iss_audit_risk": info.get("auditRisk"), "iss_board_risk": info.get("boardRisk"), "iss_comp_risk": info.get("compensationRisk"),
        "iss_shareholder_rights_risk": info.get("shareHolderRightsRisk"), "iss_overall_risk": info.get("overallRisk"),
        "pe_trailing": info.get("trailingPE"), "pe_forward": info.get("forwardPE"), "pb": info.get("priceToBook"),
        "ev_to_ebitda": info.get("enterpriseToEbitda"), "fcf_yield": div(fcf, mcap), "dividend_yield": info.get("dividendYield"),
        "employees": info.get("fullTimeEmployees"),
    }
    out.update({"name": info.get("longName") or info.get("shortName"), "sector": sector, "industry": info.get("industry"),
                "country": info.get("country"), "exchange": info.get("exchange"), "market_cap": mcap, "is_financial": bool(fin),
                "currency": info.get("financialCurrency") or info.get("currency"), "website": info.get("website"),
                "business_summary": (info.get("longBusinessSummary") or "")[:600], "signals": sig,
                "n_signals_filled": sum(v is not None for v in sig.values())})
    return out


def work(t):
    time.sleep(0.35)
    f = CACHE / f"{t.replace('/', '_')}.json"
    if f.exists():
        return t, "cached"
    try:
        o = screen(t)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(o, default=str))
        tmp.replace(f)
        status = f"ok:{o['n_signals_filled']}"
    except Exception as e:
        status = "ERR " + repr(e)[:80]
    with LOCK:
        DONE[0] += 1
        if DONE[0] % 25 == 0:
            print(time.strftime("%H:%M:%S"), "done", DONE[0], flush=True)
    return t, status


if __name__ == "__main__":
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 8
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    uni = json.loads((ROOT / "universe_raw.json").read_text())
    tickers = sorted({u["ticker"] for u in uni})[:limit]
    errs = []
    todo = tickers
    for rnd in range(4):
        errs = []
        with ThreadPoolExecutor(workers) as ex:
            for fut in as_completed([ex.submit(work, t) for t in todo]):
                t, s = fut.result()
                if s.startswith("ERR"):
                    errs.append((t, s))
        print("round", rnd, "errors", len(errs), flush=True)
        if not errs:
            break
        todo = [t for t, _ in errs]
        time.sleep(90)
    (ROOT / "screen_errors.json").write_text(json.dumps(errs))
    print("finished; errors:", len(errs), flush=True)
