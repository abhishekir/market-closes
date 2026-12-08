#!/usr/bin/env python3
"""Render a two-host market podcast episode with slides.

    python render_episode.py episode.json out.mp4 [--models DIR] [--frames-only]

episode.json:
{
  "title": "...", "session_date": "YYYY-MM-DD",
  "hosts": {"JORDAN": "am_michael", "ALEX": "af_heart"},
  "segments": [
    {"title": "Cold open", "subtitle": "optional claim line",
     "layout": "1" | "2" | "2-1" | "1-2" | "3",
     "blocks": [ <block>, ... ],
     "lines": [ {"host": "JORDAN", "text": "caption text", "say": "optional spoken text"} ]}
  ],
  "footer": "small text on every slide (sources key etc.)"
}

Blocks (each drawn as a card):
  {"type":"stats","title":opt,"cards":[{"label","value","sub","tone"}]}     tone: up|down|flat|accent|warn
  {"type":"bars","title":opt,"unit":"%","rows":[{"label","value","display":opt,"tone":opt,"sub":opt}]}
  {"type":"groups","title":opt,"unit":"%","groups":[{"name","items":[{"label","value"}]}]}
  {"type":"table","title":opt,"columns":[..],"rows":[[..]],"row_tones":[..]}   cell "▲"/"▼" auto-coloured
  {"type":"timeline","title":opt,"items":[{"when","what","tone":opt}]}
  {"type":"bullets","title":opt,"tone":opt,"items":[".."]}
  {"type":"note","text":"..","tone":opt}

Needs: kokoro-onnx, soundfile, numpy, playwright (+ Chrome/Chromium), ffmpeg.
Model files (kokoro-v1.0.onnx, voices-v1.0.bin) are downloaded from GitHub if missing.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

W, H, FPS = 1920, 1080, 30
SR = 24000
LINE_GAP = 0.30      # silence after each line (s)
SEGMENT_GAP = 0.70   # extra silence when the segment changes (s)
MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"

TONE = {"up": "#2fbf71", "down": "#ef5350", "flat": "#9aa3b2", "accent": "#4c8dff",
        "warn": "#f5b041", None: "#e8eaee", "": "#e8eaee"}
HOST_COLOR = ["#2ec4b6", "#7aa2ff", "#f5b041", "#c792ea"]


# ------------------------------------------------------------------ speech text
def speakable(s: str) -> str:
    """Light normalisation for TTS when no explicit 'say' is given."""
    s = re.sub(r"(\d)\s*pp\b", r"\1 percentage points", s)
    s = re.sub(r"\$(\d[\d,.]*)\s*[Bb]\b", r"\1 billion dollars", s)
    s = re.sub(r"\$(\d[\d,.]*)\s*[Tt]\b", r"\1 trillion dollars", s)
    s = re.sub(r"\$(\d[\d,.]*)", r"\1 dollars", s)
    s = s.replace("%", " percent").replace("−", "minus ").replace("–", " to ")
    s = s.replace("†", "").replace("‡", "")
    return re.sub(r"\s+", " ", s).strip()


# ------------------------------------------------------------------ TTS
def ensure_models(d: Path) -> tuple[Path, Path]:
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for name in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
        p = d / name
        if not p.exists() or p.stat().st_size < 1_000_000:
            print(f"downloading {name} ...", flush=True)
            tmp = p.with_suffix(".part")
            urllib.request.urlretrieve(MODEL_URL + name, tmp)
            tmp.rename(p)
        out.append(p)
    return out[0], out[1]


def synthesize(ep: dict, models: Path, work: Path):
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro

    onnx, voices = ensure_models(models)
    k = Kokoro(str(onnx), str(voices))
    hosts = ep["hosts"]
    speed = float(ep.get("speed", 1.05))
    clips, timeline, t = [], [], 0.0
    n_lines = sum(len(s["lines"]) for s in ep["segments"])
    i = 0
    for si, seg in enumerate(ep["segments"]):
        for li, line in enumerate(seg["lines"]):
            i += 1
            voice = hosts[line["host"]]
            text = line.get("say") or speakable(line["text"])
            audio, sr = k.create(text, voice=voice, speed=speed, lang="en-us")
            assert sr == SR, sr
            gap = LINE_GAP + (SEGMENT_GAP if li == len(seg["lines"]) - 1 else 0.0)
            audio = np.concatenate([audio.astype("float32"), np.zeros(int(gap * SR), "float32")])
            dur = len(audio) / SR
            timeline.append({"seg": si, "line": li, "start": t, "end": t + dur})
            clips.append(audio)
            t += dur
            print(f"  tts {i}/{n_lines} {line['host']}: {dur:.1f}s", flush=True)
    lead = np.zeros(int(0.4 * SR), "float32")
    full = np.concatenate([lead] + clips)
    for x in timeline:
        x["start"] += 0.4
        x["end"] += 0.4
    timeline[0]["start"] = 0.0
    sf.write(work / "audio.wav", full, SR)
    return timeline, len(full) / SR


# ------------------------------------------------------------------ slides
CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{width:1920px;height:1080px;background:#0d0f13;color:#e8eaee;font-family:Inter,'Inter Display',sans-serif;
 overflow:hidden;position:relative}
#prog{position:absolute;top:0;left:0;height:5px;background:#2fbf71}
#head{position:absolute;top:34px;left:80px;right:80px;display:flex;justify-content:space-between;align-items:baseline}
#seg{font-size:24px;color:#9aa3b2;font-weight:500}
#show{font-size:20px;color:#5f6775}
#title{position:absolute;top:84px;left:80px;right:80px}
#title h1{font-size:44px;font-weight:650;letter-spacing:-0.5px;line-height:1.15}
#title p{font-size:24px;color:#9aa3b2;margin-top:8px;font-style:italic}
#grid{position:absolute;top:220px;left:80px;right:80px;bottom:230px;display:grid;gap:26px;align-items:start}
.card{background:#161a21;border:1px solid #232833;border-radius:14px;padding:26px 30px;overflow:hidden;
 display:flex;flex-direction:column;min-height:0}
.card h3{font-size:23px;color:#9aa3b2;font-weight:600;margin-bottom:20px}
.stats{display:grid;gap:18px;grid-template-columns:repeat(auto-fit,minmax(250px,1fr))}
.stat{background:#1c212a;border-radius:10px;padding:24px 26px;display:flex;flex-direction:column;justify-content:center}
.stat .l{font-size:21px;color:#9aa3b2}
.stat .v{font-size:58px;font-weight:700;letter-spacing:-1px;margin-top:6px}
.stat .s{font-size:19px;color:#8a92a1;margin-top:6px}
.bars{display:flex;flex-direction:column;gap:16px}
.bar{display:grid;grid-template-columns:170px 1fr 140px;align-items:center;gap:18px;font-size:26px}
.bar .lab{color:#c9ced8;font-weight:600}
.bar .lab small{display:block;font-size:14px;color:#7b8494;font-weight:400}
.track{position:relative;height:36px}
.track .zero{position:absolute;top:-4px;bottom:-4px;width:2px;background:#3a4150}
.track .fill{position:absolute;top:0;bottom:0;border-radius:4px}
.bar .val{text-align:right;font-variant-numeric:tabular-nums;font-weight:600}
.groups{display:flex;flex-direction:column;gap:18px}
.grp{display:grid;grid-template-columns:200px 1fr;gap:18px;align-items:center}
.grp .gn{font-size:23px;color:#9aa3b2;font-weight:600}
.chips{display:flex;flex-wrap:wrap;gap:10px}
.chip{background:#1c212a;border-radius:8px;padding:10px 16px;font-size:25px;font-variant-numeric:tabular-nums}
.chip b{font-weight:650;margin-right:8px;color:#e8eaee}
table{width:100%;border-collapse:collapse;font-size:25px;font-variant-numeric:tabular-nums}
th{color:#7b8494;font-weight:500;text-align:left;padding:8px 12px;border-bottom:1px solid #2a303c;font-size:20px}
td{padding:11px 12px;border-bottom:1px solid #1f242d}
td:first-child{font-weight:650}
.tl{display:flex;flex-direction:column;gap:20px}
.ti{display:grid;grid-template-columns:250px 18px 1fr;gap:18px;align-items:start;font-size:26px;line-height:1.3}
.ti .w{color:#7aa2ff;font-weight:600;text-align:right}
.ti .dot{width:13px;height:13px;border-radius:50%;margin-top:10px}
ul{list-style:none;display:flex;flex-direction:column;gap:16px;font-size:26px;line-height:1.35}
li{padding-left:22px;position:relative}
li:before{content:'';position:absolute;left:0;top:13px;width:8px;height:8px;border-radius:50%;background:var(--dot,#4c8dff)}
.note{font-size:24px;line-height:1.4}
#cap{position:absolute;left:0;right:0;bottom:0;height:178px;background:#0a0c10;border-top:1px solid #1f242d;
 padding:30px 80px;display:grid;grid-template-columns:150px 1fr;gap:26px;align-items:start}
#who{font-size:22px;font-weight:700;letter-spacing:1.5px;padding-top:4px}
#line{font-size:31px;line-height:1.38;color:#f1f3f6}
#foot{position:absolute;bottom:186px;left:80px;right:80px;font-size:15px;color:#5f6775;text-align:right}
"""


def esc(s) -> str:
    return html.escape(str(s))


def tone_for(v: float, flat=0.25) -> str:
    return "up" if v > flat else "down" if v < -flat else "flat"


def fmt_pct(v: float) -> str:
    return f"{v:+.2f}%".replace("-", "−")


def block_html(b: dict) -> str:
    t = b.get("type")
    title = f"<h3>{esc(b['title'])}</h3>" if b.get("title") else ""
    if t == "stats":
        cells = "".join(
            f"<div class='stat'><div class='l'>{esc(c.get('label',''))}</div>"
            f"<div class='v' style='color:{TONE.get(c.get('tone'),TONE[None])}'>{esc(c['value'])}</div>"
            f"<div class='s'>{esc(c.get('sub',''))}</div></div>" for c in b["cards"])
        return f"<div class='card'>{title}<div class='stats'>{cells}</div></div>"
    if t == "bars":
        rows = b["rows"]
        vals = [float(r["value"]) for r in rows]
        lo, hi = min(0.0, *vals), max(0.0, *vals)
        span = (hi - lo) or 1.0
        z = (0 - lo) / span * 100
        out = []
        for r in rows:
            v = float(r["value"])
            tone = r.get("tone") or tone_for(v)
            left = min(z, (v - lo) / span * 100)
            width = abs(v) / span * 100
            disp = r.get("display") or (fmt_pct(v) if b.get("unit", "%") == "%" else f"{v:g}")
            sub = f"<small>{esc(r['sub'])}</small>" if r.get("sub") else ""
            out.append(
                f"<div class='bar'><div class='lab'>{esc(r['label'])}{sub}</div>"
                f"<div class='track'><div class='fill' style='left:{left:.2f}%;width:{max(width,0.4):.2f}%;"
                f"background:{TONE[tone]}'></div><div class='zero' style='left:{z:.2f}%'></div></div>"
                f"<div class='val' style='color:{TONE[tone]}'>{esc(disp)}</div></div>")
        return f"<div class='card'>{title}<div class='bars'>{''.join(out)}</div></div>"
    if t == "groups":
        gs = []
        for g in b["groups"]:
            chips = "".join(
                f"<span class='chip'><b>{esc(i['label'])}</b>"
                f"<span style='color:{TONE[tone_for(float(i['value']))]}'>{fmt_pct(float(i['value']))}</span></span>"
                for i in g["items"])
            gs.append(f"<div class='grp'><div class='gn'>{esc(g['name'])}</div><div class='chips'>{chips}</div></div>")
        return f"<div class='card'>{title}<div class='groups'>{''.join(gs)}</div></div>"
    if t == "table":
        head = "".join(f"<th>{esc(c)}</th>" for c in b["columns"])
        body = []
        for r in b["rows"]:
            tds = []
            for c in r:
                s = str(c)
                col = TONE["up"] if s.startswith("+") or s.startswith("▲") else \
                    TONE["down"] if s.startswith("−") or s.startswith("-") or s.startswith("▼") else None
                style = f" style='color:{col}'" if col else ""
                tds.append(f"<td{style}>{esc(s)}</td>")
            body.append("<tr>" + "".join(tds) + "</tr>")
        return f"<div class='card'>{title}<table><tr>{head}</tr>{''.join(body)}</table></div>"
    if t == "timeline":
        items = "".join(
            f"<div class='ti'><div class='w'>{esc(i['when'])}</div>"
            f"<div class='dot' style='background:{TONE.get(i.get('tone'),TONE['accent'])}'></div>"
            f"<div>{esc(i['what'])}</div></div>" for i in b["items"])
        return f"<div class='card'>{title}<div class='tl'>{items}</div></div>"
    if t == "bullets":
        dot = TONE.get(b.get("tone"), TONE["accent"])
        items = "".join(f"<li>{esc(i)}</li>" for i in b["items"])
        tcol = f" style='color:{dot}'" if b.get("tone") else ""
        h = f"<h3{tcol}>{esc(b['title'])}</h3>" if b.get("title") else ""
        return f"<div class='card' style='--dot:{dot}'>{h}<ul>{items}</ul></div>"
    if t == "note":
        return f"<div class='card'><div class='note' style='color:{TONE.get(b.get('tone'),TONE[None])}'>{esc(b['text'])}</div></div>"
    raise ValueError(f"unknown block type {t}")


LAYOUT = {"1": "1fr", "2": "1fr 1fr", "3": "1fr 1fr 1fr", "2-1": "2fr 1fr", "1-2": "1fr 2fr", "3-2": "3fr 2fr"}


def slide_html(ep: dict, seg: dict, si: int) -> str:
    cols = LAYOUT.get(seg.get("layout", "1"), "1fr")
    blocks = "".join(block_html(b) for b in seg.get("blocks", []))
    sub = f"<p>{esc(seg['subtitle'])}</p>" if seg.get("subtitle") else ""
    label = "Cold open" if si == 0 and seg.get("cold_open", True) else f"Segment {si}"
    return f"""<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body>
<div id='prog'></div>
<div id='head'><div id='seg'>{esc(label)}: {esc(seg['title'])}</div><div id='show'>{esc(ep.get('show','Market Close'))} · {esc(ep.get('session_label', ep.get('session_date','')))}</div></div>
<div id='title'><h1>{esc(seg.get('headline', seg['title']))}</h1>{sub}</div>
<div id='grid' style='grid-template-columns:{cols}'>{blocks}</div>
<div id='foot'>{esc(ep.get('footer',''))}</div>
<div id='cap'><div id='who'></div><div id='line'></div></div>
</body></html>"""


def find_browser() -> str | None:
    """A Chrome/Chromium binary already on this machine, whatever Playwright version is installed.

    Order: $CHROME; browsers preinstalled under $PLAYWRIGHT_BROWSERS_PATH (or /opt/pw-browsers,
    ~/.cache/ms-playwright), newest build first; then Chrome/Chromium on PATH. Returns None to let
    Playwright use its own bundled browser.
    """
    import glob
    if os.environ.get("CHROME"):
        return os.environ["CHROME"]
    roots = [os.environ.get("PLAYWRIGHT_BROWSERS_PATH"), "/opt/pw-browsers",
             os.path.expanduser("~/.cache/ms-playwright")]
    pats = ["chromium-*/chrome-linux*/chrome", "chromium_headless_shell-*/chrome-headless-shell-linux*/chrome-headless-shell",
            "chromium-*/chrome-mac*/Chromium.app/Contents/MacOS/Chromium"]
    def build(p):
        m = re.search(r"-(\d+)/", p)
        return int(m.group(1)) if m else 0
    for root in filter(None, roots):
        found = [p for pat in pats for p in glob.glob(os.path.join(root, pat)) if os.access(p, os.X_OK)]
        if found:
            return max(found, key=build)
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        if shutil.which(name):
            return shutil.which(name)
    return None


def draw_frames(ep: dict, timeline: list, total: float, work: Path, only: set | None = None):
    from playwright.sync_api import sync_playwright
    hosts = list(ep["hosts"])
    exe = find_browser()
    print(f"browser: {exe or 'Playwright default'}", flush=True)
    frames = []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        page = b.new_page(viewport={"width": W, "height": H})
        cur = None
        for k, x in enumerate(timeline):
            if only is not None and k not in only:
                continue
            seg = ep["segments"][x["seg"]]
            line = seg["lines"][x["line"]]
            if cur != x["seg"]:
                page.set_content(slide_html(ep, seg, x["seg"]), wait_until="load")
                page.evaluate("document.fonts.ready")
                cur = x["seg"]
            color = HOST_COLOR[hosts.index(line["host"]) % len(HOST_COLOR)]
            page.evaluate(
                """([who, color, text, prog]) => {
                     const w = document.getElementById('who'); w.textContent = who; w.style.color = color;
                     document.getElementById('line').textContent = text;
                     document.getElementById('prog').style.width = prog + '%'; }""",
                [line["host"], color, line["text"], 100 * x["start"] / total])
            f = work / f"f{k:04d}.jpg"
            page.screenshot(path=str(f), type="jpeg", quality=92)
            frames.append(f)
        b.close()
    return frames


# ------------------------------------------------------------------ video
def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"command failed: {' '.join(cmd[:6])}...\n{r.stderr[-2000:]}")


def encode(timeline, frames, total, work: Path, out: Path):
    parts = []
    for k, (x, f) in enumerate(zip(timeline, frames)):
        start_f = round(x["start"] * FPS)
        end_f = round(total * FPS) if k == len(timeline) - 1 else round(timeline[k + 1]["start"] * FPS)
        n = max(1, end_f - start_f)
        tmp, final = work / f"p{k:04d}.tmp.mp4", work / f"p{k:04d}.mp4"
        run(["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS), "-i", str(f),
             "-vf", "format=yuv420p,loop=-1:1", "-frames:v", str(n), "-r", str(FPS),
             "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-tune", "stillimage",
             "-pix_fmt", "yuv420p", str(tmp)])
        tmp.rename(final)
        parts.append(final)
    lst = work / "parts.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
         str(work / "video.mp4")])
    tmp = out.with_name(out.stem + ".tmp.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(work / "video.mp4"), "-i", str(work / "audio.wav"),
         "-map", "0:v", "-map", "1:a", "-c:v", "copy",
         "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "96k", "-ar", str(SR),
         "-movflags", "+faststart", "-shortest", str(tmp)])
    tmp.rename(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("episode")
    ap.add_argument("out")
    ap.add_argument("--models", default=os.path.expanduser("~/.cache/kokoro"))
    ap.add_argument("--work", default=None)
    ap.add_argument("--frames-only", action="store_true",
                    help="skip TTS; draw the first line of every segment with fake timing, for a look")
    a = ap.parse_args()
    ep = json.loads(Path(a.episode).read_text())
    out = Path(a.out).resolve()
    work = Path(a.work or tempfile.mkdtemp(prefix="episode-"))
    work.mkdir(parents=True, exist_ok=True)

    if a.frames_only:
        timeline, t = [], 0.0
        for si, seg in enumerate(ep["segments"]):
            for li, _ in enumerate(seg["lines"]):
                timeline.append({"seg": si, "line": li, "start": t, "end": t + 5})
                t += 5
        firsts = {k for k, x in enumerate(timeline) if x["line"] == 0}
        frames = draw_frames(ep, timeline, t, work, only=firsts)
        for f in frames:
            shutil.copy(f, out.parent / f"preview-{f.name}")
        print("previews:", [str(out.parent / f"preview-{f.name}") for f in frames])
        return

    print("synthesizing speech ...", flush=True)
    timeline, total = synthesize(ep, Path(a.models), work)
    print(f"audio {total/60:.1f} min; drawing {len(timeline)} frames ...", flush=True)
    frames = draw_frames(ep, timeline, total, work)
    print("encoding ...", flush=True)
    encode(timeline, frames, total, work, out)
    (out.with_suffix(".timeline.json")).write_text(json.dumps(
        {"total": total, "lines": [{**x, "host": ep["segments"][x["seg"]]["lines"][x["line"]]["host"],
                                     "text": ep["segments"][x["seg"]]["lines"][x["line"]]["text"]}
                                    for x in timeline]}, indent=1))
    print(f"done: {out} ({total/60:.1f} min)")


if __name__ == "__main__":
    main()
