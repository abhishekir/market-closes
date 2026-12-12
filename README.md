# market-closes

Daily US closes for my market brief, written to `data/YYYY-MM-DD.json` by a GitHub Action after the close.

Why it exists: the Claude scheduled task can't reach price APIs from its sandbox, and its web fetcher serves saved copies of quote pages, which can be days or months old. It can read `raw.githubusercontent.com`, and a file path that is new each day can't come back as a stale copy.

- `fetch_closes.py`: Yahoo (one batched yfinance request) → Stooq → Finnhub (optional), accepting only bars dated the session date; plus the official 10Y from Treasury's daily CSV.
- `.github/workflows/closes.yml`: runs at :17 and :47 past 20–22 UTC and at 23:17 UTC on weekdays. A run before 16:10 New York time (GitHub often starts scheduled runs hours late) writes the previous session instead. Later runs refresh values and fill gaps without dropping anything already found.
- Backfill: Actions → closes → Run workflow → `session_date`.
- Optional: add a free Finnhub key as repo secret `FINNHUB_API_KEY` to get a third fallback.

The file holds tickers and prices only: no positions or sizes.

## Timing

GitHub starts scheduled runs on this repo hours late, so the fetch is started by a push instead:
- A Claude scheduled task, "Start market-closes fetch after the close", runs weekdays at 1:22 PM PT. If today's file isn't there yet, it pushes `trigger/last-run.txt`, which runs `closes.yml` at once; the file lands about 40 seconds later. This is the one the 3:07 PM PT brief relies on.
- Any push to `trigger/` does the same (handy from a chat session).
- `closes.yml`'s own schedule after the close, as a late backstop.

