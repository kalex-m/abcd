"""Market caps from yfinance fast_info (chart-endpoint based; works while Yahoo blocks quoteSummary)."""
import json, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import yfinance as yf
R = Path(__file__).resolve().parent
tk = sorted({u["ticker"] for u in json.loads((R / "universe_raw.json").read_text())})
def one(t):
    for a in range(3):
        try:
            fi = yf.Ticker(t).fast_info
            return t, {"mcap": fi["marketCap"], "shares": fi["shares"], "price": fi["lastPrice"], "currency": fi["currency"]}
        except Exception:
            time.sleep(1 + a)
    return t, None
with ThreadPoolExecutor(5) as ex:
    res = dict(ex.map(one, tk))
ok = {k: v for k, v in res.items() if v and v["mcap"]}
(R / "mcap.json").write_text(json.dumps(ok))
print("market caps:", len(ok), "of", len(tk))
