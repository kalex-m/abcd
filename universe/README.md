# Universe research (run 20261129-universe)

Phase 1 (done): universe of 1,598 companies in 144 Yahoo industries (top 15 each), SEC XBRL + price screen, credit heuristic, flags.
Phase 2 (not started): one dossier per company (`BRIEF_DOSSIER.md` -> `dossiers/<T>.md`), 144 industry market maps.

Files: universe_raw.json (universe) · marketcaps.py / mcap.json · screen2.py (EDGAR + prices) -> cache2/ · screen.py (old yfinance .info path, blocked by Yahoo) -> cache/ (391 good records kept as fallback) · score.py -> scored.json · sector_stats.json · scorecard_lines.json.
Rebuild: python3 universe/marketcaps.py && python3 universe/screen2.py && python3 universe/score.py
Report: Claude Doc "Universe Research: Top 15 Companies in Every Industry".
