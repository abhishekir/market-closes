#!/usr/bin/env python3
"""Fetch the session's official closes and write data/YYYY-MM-DD.json.

Runs in GitHub Actions after the US close. Sources, in order per ticker:
  1. Yahoo Finance via yfinance (one batched request, no key)
  2. Stooq daily CSV (no key)
  3. Finnhub /quote (only if FINNHUB_API_KEY is set; free key)
A value is accepted only if its bar is dated the session date.
Each run refetches everything and merges: a later run can fill or refresh
a value, but never replaces a present value with a missing one.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import sys
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (market-closes; personal use)"}
DATA_DIR = Path(__file__).resolve().parent / "data"

TICKERS = [
    # benchmarks
    "SPY", "QQQ", "SMH",
    # holdings
    "ANET", "AVGO", "TSLA", "GOOG", "AMZN", "SCHG", "VOO",
    # semis
    "NVDA", "AMD", "QCOM", "ARM", "MRVL", "MU", "SNDK", "TSM", "INTC",
    "ASML", "AMAT", "LRCX", "KLAC", "SNPS", "CDNS",
    # other watchlist
    "AAPL", "MSFT", "META", "NFLX", "ORCL", "CRM", "NOW", "ADBE", "INTU",
    "PANW", "CRWD", "DELL", "SPCX",
]
INDICES = {"^GSPC": "sp500", "^NDX": "nasdaq100", "^VIX": "vix"}


# ---------------------------------------------------------------- helpers
def http_get(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def pct(close: float, prev: float | None) -> float | None:
    if prev in (None, 0):
        return None
    return round((close / prev - 1) * 100, 4)


def record(close, prev, o, h, l, v, bar_date, source) -> dict:
    return {
        "close": round(float(close), 4),
        "prev_close": None if prev is None else round(float(prev), 4),
        "pct": pct(float(close), None if prev is None else float(prev)),
        "open": None if o is None else round(float(o), 4),
        "high": None if h is None else round(float(h), 4),
        "low": None if l is None else round(float(l), 4),
        "volume": None if v is None else int(v),
        "bar_date": bar_date,
        "source": source,
    }


def resolve_session(now: dt.datetime) -> str | None:
    override = os.environ.get("SESSION_DATE", "").strip()
    if override:
        dt.date.fromisoformat(override)  # validate
        return override
    # Today once the close has settled; otherwise the latest earlier weekday.
    # GitHub often starts scheduled runs hours late (on this repo, the next
    # morning), so a late run still writes the session it was meant for.
    d = now.date()
    if now.weekday() >= 5 or (now.hour, now.minute) < (16, 10):
        d -= dt.timedelta(days=1)
        while d.weekday() >= 5:
            d -= dt.timedelta(days=1)
    return d.isoformat()


# ---------------------------------------------------------------- sources
def from_yahoo(symbols: list[str], session: str) -> dict:
    try:
        import yfinance as yf
    except ImportError:
        return {}
    out = {}
    try:
        df = yf.download(symbols, period="1mo", interval="1d", auto_adjust=False,
                         group_by="ticker", threads=False, progress=False)
    except Exception as e:  # rate limit, network
        print(f"yahoo batch failed: {e}", file=sys.stderr)
        return {}
    for sym in symbols:
        try:
            sub = df[sym].dropna(subset=["Close"])
        except Exception:
            continue
        dates = [d.date().isoformat() for d in sub.index]
        if session not in dates:
            continue
        i = dates.index(session)
        row = sub.iloc[i]
        prev = float(sub["Close"].iloc[i - 1]) if i >= 1 else None
        vol = row.get("Volume")
        vol = None if vol is None or vol != vol else vol  # NaN check
        out[sym] = record(row["Close"], prev, row.get("Open"), row.get("High"),
                          row.get("Low"), vol, session, "yahoo")
    return out


def from_stooq(sym: str, session: str) -> dict | None:
    s = {"^GSPC": "^spx", "^NDX": "^ndx", "^VIX": "^vix"}.get(sym, f"{sym.lower()}.us")
    try:
        text = http_get(f"https://stooq.com/q/d/l/?s={s}&i=d")
    except Exception as e:
        print(f"stooq {sym} failed: {e}", file=sys.stderr)
        return None
    rows = [r for r in csv.DictReader(io.StringIO(text)) if r.get("Date")]
    for i, r in enumerate(rows):
        if r["Date"] == session:
            prev = float(rows[i - 1]["Close"]) if i > 0 else None
            vol = r.get("Volume")
            return record(r["Close"], prev, r.get("Open"), r.get("High"), r.get("Low"),
                          float(vol) if vol not in (None, "") else None, session, "stooq")
    return None


def from_finnhub(sym: str, session: str, key: str) -> dict | None:
    if sym.startswith("^"):
        return None  # free tier has no indices
    try:
        q = json.loads(http_get(f"https://finnhub.io/api/v1/quote?symbol={sym}&token={key}"))
    except Exception as e:
        print(f"finnhub {sym} failed: {e}", file=sys.stderr)
        return None
    if not q.get("t") or not q.get("c"):
        return None
    bar_date = dt.datetime.fromtimestamp(q["t"], NY).date().isoformat()
    if bar_date != session:
        return None
    return record(q["c"], q.get("pc"), q.get("o"), q.get("h"), q.get("l"), None,
                  bar_date, "finnhub")


def treasury_10y(session: str) -> dict | None:
    """Official 10Y par yield from Treasury's daily yield-curve CSV."""
    year = int(session[:4])
    rows = []
    for y in (year, year - 1):
        url = ("https://home.treasury.gov/resource-center/data-chart-center/"
               f"interest-rates/daily-treasury-rates.csv/{y}/all?"
               f"type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
        try:
            text = http_get(url)
        except Exception as e:
            print(f"treasury {y} failed: {e}", file=sys.stderr)
            continue
        for r in csv.DictReader(io.StringIO(text)):
            try:
                d = dt.datetime.strptime(r["Date"], "%m/%d/%Y").date().isoformat()
                rows.append((d, float(r["10 Yr"])))
            except (KeyError, ValueError):
                continue
        if len([d for d, _ in rows if d < session]) >= 1:
            break
    rows = sorted(set(rows), reverse=True)
    on_or_before = [r for r in rows if r[0] <= session]
    if not on_or_before:
        return None
    if on_or_before[0][0] == session:
        prev = on_or_before[1] if len(on_or_before) > 1 else (None, None)
        return {"date": session, "value": on_or_before[0][1],
                "prev_date": prev[0], "prev_value": prev[1], "source": "treasury.gov"}
    # session row not posted yet: give the latest official row as "previous"
    return {"date": None, "value": None, "prev_date": on_or_before[0][0],
            "prev_value": on_or_before[0][1], "source": "treasury.gov (session not posted)"}


# ---------------------------------------------------------------- main
def merge(old: dict | None, new: dict | None) -> dict | None:
    return new if new is not None else old


def build(session: str, existing: dict | None, fetchers: dict) -> dict:
    existing = existing or {}
    old_t = existing.get("tickers", {})
    old_i = existing.get("indices", {})

    yahoo = fetchers["yahoo"](TICKERS + list(INDICES), session)
    key = os.environ.get("FINNHUB_API_KEY", "").strip()

    def pick(sym):
        rec = yahoo.get(sym)
        if rec is None:
            rec = fetchers["stooq"](sym, session)
        if rec is None and key:
            rec = fetchers["finnhub"](sym, session, key)
        return rec

    tickers = {s: merge(old_t.get(s), pick(s)) for s in TICKERS}
    indices = {name: merge(old_i.get(name), pick(sym)) for sym, name in INDICES.items()}

    ty = fetchers["treasury"](session)
    old_ty = existing.get("treasury_10y")
    if ty is None or (ty.get("value") is None and old_ty and old_ty.get("value") is not None):
        ty = old_ty

    missing = [s for s, r in tickers.items() if r is None]
    return {
        "session_date": session,
        "generated_at": dt.datetime.now(NY).isoformat(timespec="seconds"),
        "tickers": tickers,
        "indices": indices,
        "treasury_10y": ty,
        "missing": missing,
        "counts": {"tickers": len(TICKERS), "have": len(TICKERS) - len(missing),
                   "by_source": {src: sum(1 for r in tickers.values() if r and r["source"] == src)
                                 for src in ("yahoo", "stooq", "finnhub")}},
    }


def main() -> int:
    session = resolve_session(dt.datetime.now(NY))
    if session is None:
        print("before 16:10 ET or weekend; nothing to do")
        return 0
    path = DATA_DIR / f"{session}.json"
    existing = json.loads(path.read_text()) if path.exists() else None
    fetchers = {"yahoo": from_yahoo, "stooq": from_stooq,
                "finnhub": from_finnhub, "treasury": treasury_10y}
    out = build(session, existing, fetchers)
    if out["tickers"].get("SPY") is None:
        # No SPY bar dated today from any source: holiday, or every source is down.
        print(f"no session-dated SPY bar for {session}; not writing (holiday or sources down)")
        return 0
    DATA_DIR.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, indent=1, sort_keys=False) + "\n")
    c = out["counts"]
    print(f"wrote {path.name}: {c['have']}/{c['tickers']} tickers {c['by_source']}, "
          f"10Y={out['treasury_10y']}, missing={out['missing']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
