#!/usr/bin/env python3
"""Decide what a closes-waiter run should do, and sleep until the close if needed.

GitHub often starts scheduled runs hours late on this repo, so the waiter workflow is
scheduled many times a day. Each run:
  - exits at once on weekends, or if today's file is already complete;
  - exits at once if the close (TARGET, New York time) is more than MAX_WAIT away,
    leaving it to a later run;
  - otherwise sleeps until TARGET and tells the workflow to fetch.
Writes fetch=true/false to $GITHUB_OUTPUT.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
TARGET = dt.time(16, 12)                 # 12 minutes after the regular close
MAX_WAIT = dt.timedelta(hours=5, minutes=40)   # GitHub-hosted jobs stop at 6 hours
DATA = Path(__file__).resolve().parent / "data"


def complete(day: dt.date) -> bool:
    p = DATA / f"{day.isoformat()}.json"
    if not p.exists():
        return False
    d = json.loads(p.read_text())
    gen = dt.datetime.fromisoformat(d["generated_at"])
    return not d.get("missing") and gen.astimezone(NY).time() >= dt.time(16, 10) \
        and gen.astimezone(NY).date() == day


def plan(now: dt.datetime) -> tuple[str, float]:
    """Returns (action, seconds_to_sleep). action: skip-weekend | skip-done | skip-early | fetch."""
    if now.weekday() >= 5:
        return "skip-weekend", 0
    target = dt.datetime.combine(now.date(), TARGET, NY)
    if now >= target:
        return ("skip-done", 0) if complete(now.date()) else ("fetch", 0)
    wait = target - now
    if wait > MAX_WAIT:
        return "skip-early", 0
    return "fetch", wait.total_seconds()


def main() -> int:
    action, secs = plan(dt.datetime.now(NY))
    print(f"{dt.datetime.now(NY):%Y-%m-%d %H:%M %Z}: {action}, sleep {secs/60:.0f} min", flush=True)
    if secs > 0:
        time.sleep(secs)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"fetch={'true' if action == 'fetch' else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
