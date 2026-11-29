# Company dossier brief (universe run 20261129-universe)

You are one analyst covering ONE company across five mandates. Repo root `/home/user/abcd` (Linux, `python3`). Date: 2026-11-29 (last close 2026-11-27).
Helpers: `scripts/lib/edgar.py` (SEC with required header, rate limit: `recent_filings`, `companyfacts`, `annual_series`, `full_text_search`) and `scripts/lib/prices.py` (yFinance last). **Never FMP.** Yahoo's per-company endpoint is blocked for this IP: use EDGAR and company sources, not `yf.Ticker(...).info`. Do not spoof browser user agents. Analyst views, price targets and news narratives are context, never evidence. Every number carries a source URL and as-of date.

## Input (read first, this company only)
`universe/scored.json` → the entry whose `ticker` is yours: 45 quantitative signals (from SEC XBRL and prices), peer percentiles inside its industry, a heuristic credit score and bucket, risk flags and opportunity flags. Treat it as a starting point and **verify anything that looks odd** against the filing; XBRL tag choice can be wrong, especially for banks, insurers and foreign filers.

## The five mandates (one section each)
1. **Equity research.** Latest 10-K (or 20-F/40-F) and last 4 10-Qs/6-Ks, latest earnings release, latest call: revenue growth, operating margin, capex, free cash flow, what changed vs the prior year and why; benchmark against 2 direct and 1 indirect peer (name them; pull their numbers from their filings, not from memory).
2. **Due diligence.** Ownership and governance (DEF 14A: pay metrics, board independence, dual-class control; Form 4 open-market buys vs 10b5-1 sales; SC 13D/13G), debt obligations and maturities, litigation and regulatory penalties (legal-proceedings note, 8-K Items 1.01/4.01/4.02/5.02, NT filings, SEC comment letters), news reputation (only to flag events; verify against filings). **Cross-check:** list every discrepancy between sources (for example the release says X, the 10-Q says Y) or write "none found".
3. **Competitive intelligence.** Use what is reachable without paid tools: competitors' filings, product announcements and 8-Ks, press releases, job and pricing pages, regulator and industry data. Say plainly that web-traffic and keyword data were not available (no Similarweb/Ahrefs access). End with a **competitive threat assessment**: top 3 threats, each with evidence, direction (rising/stable/falling) and what it could cost this company.
4. **Credit risk.** Using the scored signals plus qualitative inputs (maturity ladder and covenants from the debt footnote, ratings if disclosed, supply-chain concentration and vulnerabilities from the 10-K, sector and macro exposure to rates, the dollar, oil and credit spreads), list **at least 30 distinct signals** you used (the scored ones count; add the qualitative ones), then give a **1-year probability-of-default band** (`<0.5%`, `0.5-2%`, `2-5%`, `5-15%`, `>15%`) and a **credit resilience score 0-100** with a 3-line justification. State clearly that it is an analyst estimate, not a rating.
5. **Corroboration.** Test the fundamentals against the macro backdrop in `runs/20261126-full_hunt/regime.json` (late Overheat; markets pricing Slowdown; Fed leaning to hike; 10y ~4.9%; HY spreads 3.72%; dollar +4.8% over 3m): which way does each of the company's main drivers point, and where do the fundamentals and the macro data disagree?

## Output (atomic: write `<path>.tmp`, then `mv`)
`universe/dossiers/<TICKER>.md`, at most 1,400 words, in this order:
1. `## Verdict` (3 lines): quality now (strong/average/weak), the single biggest risk, the single biggest opportunity.
2. `## Risk flags` and `## Opportunities`: bullets, each **fact → source URL (as-of date) → what it means → confidence (high/medium/low)**.
3. The five mandate sections, short.
4. `## Credit model`: the 30+ signals as a compact table (signal · value · source), the PD band and score.
5. `## Coverage`: each of the five mandates as `covered`, `partial` or `unreachable` with the reason. Never present partial coverage as complete.
6. `## Sources`: every URL used.
Last line exactly: `<!-- COMPLETE -->`. Validate: `python3 scripts/lib/validate.py check universe/dossiers/<TICKER>.md` must print OK.

Scratch files only in `/tmp/claude-0/-home-user-abcd/972a45b1-c2d4-550c-82a7-8ab8c6b660c3/scratchpad/dossier-<TICKER>/`.

## Final reply
Under 60 words: verdict line, biggest risk, biggest opportunity, and any mandate marked partial or unreachable.
