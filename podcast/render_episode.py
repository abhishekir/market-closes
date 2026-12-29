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
     "lines": [ {"host": "JORDAN", "text": "caption text", "say": "optional spoken text",
                 "pause": optional seconds of silence after the line, "speed": optional voice speed} ]}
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

Needs: kokoro-onnx, soundfile, numpy, Pillow, and ffmpeg (on PATH, or `pip install imageio-ffmpeg`).
Slides are drawn with Pillow by default; --engine browser uses Playwright + Chromium instead.
Inter fonts come from fonts/ next to this script, else from the repo on GitHub.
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


LETTERS = re.compile(r"(?<!\w)[A-Z](?: [A-Z])+(?=(?:['’]?s)?(?![\w/]))")
# At the start of a sentence "A" may be the word "a" ("A G P U cluster"). It is the letter before a vowel-sounding
# letter (the word would be "an" there) and in these names.
LETTER_A = re.compile(r"A (?:[AEFHILMNORSX]|P I|W S|G I|C L|T M|T and T|(?:P|D R)(?! [A-Z]\b))")


def letter_a(s: str) -> str:
    """The voice reads a spaced-out "A" as the word "a" ("uh W S"); "eigh" makes it say the letter's name."""
    def fix(m):
        run, before = m.group(), s[:m.start()].rstrip()
        if run in ("A I", "A P I"):
            return run.replace(" ", "")  # read correctly as one word
        word = run[0] == "A" and (not before or before[-1] in ".!?:(\"'“‘") and not LETTER_A.match(s, m.start())
        return "A" * word + run[word:].replace("A", "eigh")
    return LETTERS.sub(fix, s)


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
            text = letter_a(line.get("say") or speakable(line["text"]))
            audio, sr = k.create(text, voice=voice, speed=float(line.get("speed", speed)), lang="en-us")
            assert sr == SR, sr
            gap = float(line["pause"]) if "pause" in line else \
                LINE_GAP + (SEGMENT_GAP if li == len(seg["lines"]) - 1 else 0.0)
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


# ------------------------------------------------------------------ slides without a browser (Pillow)
FONT_URL = "https://raw.githubusercontent.com/abhishekir/market-closes/main/podcast/fonts/"
FONT_FILES = {"r": "Inter-Regular.otf", "m": "Inter-Medium.otf", "sb": "Inter-SemiBold.otf",
              "b": "Inter-Bold.otf", "i": "Inter-Italic.otf"}
TAG_DOT = {"🟠": "#f59e0b", "🔵": "#3b82f6", "⚫": "#3f4652"}


def ensure_fonts(cache: Path) -> dict:
    """Inter from next to this script, else from the repo on GitHub (cached)."""
    here = Path(__file__).resolve().parent / "fonts"
    out = {}
    for k, name in FONT_FILES.items():
        p = here / name
        if not p.exists():
            p = cache / name
            if not p.exists():
                cache.mkdir(parents=True, exist_ok=True)
                tmp = p.with_suffix(".part")
                urllib.request.urlretrieve(FONT_URL + name, tmp)
                tmp.rename(p)
        out[k] = str(p)
    return out


class PilSlides:
    BG, CARD, CARD_LINE, TILE = "#0d0f13", "#161a21", "#232833", "#1c212a"
    MUTED, DIM, FAINT, TEXT = "#9aa3b2", "#7b8494", "#5f6775", "#e8eaee"
    GX0, GX1, GY0, GY1, GAP = 80, 1840, 220, 850, 26
    PADX, PADY = 30, 26

    def __init__(self, fonts: dict):
        from PIL import ImageFont
        self.F = fonts
        self._cache = {}
        self.ImageFont = ImageFont

    def font(self, w: str, size: int):
        key = (w, size)
        if key not in self._cache:
            self._cache[key] = self.ImageFont.truetype(self.F[w], size, layout_engine=self.ImageFont.Layout.BASIC)
        return self._cache[key]

    # ---- text helpers
    def wrap(self, text: str, font, width: float) -> list[str]:
        words, lines, cur = str(text).split(), [], ""
        for wd in words:
            while font.getlength(wd) > width and len(wd) > 1:  # one word wider than the line: break it
                n = max(1, sum(font.getlength(wd[:k]) <= width for k in range(1, len(wd))))
                n = max(wd.rfind("-", 0, n), wd.rfind("/", 0, n)) + 1 or n  # after a hyphen or slash if there is one
                if cur:
                    lines.append(cur)
                    cur = ""
                lines.append(wd[:n])
                wd = wd[n:]
            t = (cur + " " + wd).strip()
            if font.getlength(t) <= width or not cur:
                cur = t
            else:
                lines.append(cur)
                cur = wd
        if cur:
            lines.append(cur)
        return lines or [""]

    def text_block(self, d, x, y, text, font, width, color, lh, draw=True):
        lines = self.wrap(text, font, width)
        if draw:
            for n, ln in enumerate(lines):
                d.text((x, y + n * lh), ln, font=font, fill=color)
        return len(lines) * lh

    def fit(self, text, w: str, size: int, width: float, low: int, lines: int = 1):
        """(font, lines) for text: unchanged if it fits on one line, else smaller, else wrapped at the low size.

        With lines > 1, wrapping onto up to that many lines comes before going below three quarters of the size."""
        text = str(text)
        for z in range(size, low - 1, -1):
            f = self.font(w, z)
            if f.getlength(text) <= width:
                return f, [text]
            if lines > 1 and z <= size * 0.75:
                ls = self.wrap(text, f, width)
                if len(ls) <= lines:
                    return f, ls
        return f, self.wrap(text, f, width)

    def cell_text(self, d, x, y, s, font, color, draw=True):
        """Text that may start with a tag emoji (drawn as a dot)."""
        s = str(s)
        for e, col in TAG_DOT.items():
            if s.startswith(e):
                if draw:
                    r = font.size * 0.42
                    cy = y + font.size * 0.62
                    d.ellipse([x, cy - r, x + 2 * r, cy + r], fill=col)
                return self.cell_text(d, x + font.size * 1.25, y, s[len(e):].strip(), font, color, draw) + font.size * 1.25
        if draw:
            d.text((x, y), s, font=font, fill=color)
        return font.getlength(s)

    # ---- blocks: each returns its height; draws only when draw=True
    def block(self, d, b, x, y, w, draw=True):
        t = b.get("type")
        ix, iw = x + self.PADX, w - 2 * self.PADX
        cy = y + self.PADY
        title = b.get("title")
        if title and t != "bullets":
            cy += self.block_title(d, ix, cy, title, iw, self.MUTED, draw)
        fn = getattr(self, "b_" + t, None)
        if fn is None:
            raise ValueError(f"unknown block type {t}")
        cy += fn(d, b, ix, cy, iw, draw)
        h = cy + self.PADY - y
        return h

    def block_title(self, d, x, y, title, w, color, draw):
        f, lines = self.fit(title, "sb", 23, w, 18)
        if draw:
            for n, ln in enumerate(lines):
                d.text((x, y + n * 28), ln, font=f, fill=color)
        return 28 * len(lines) + 20

    def card(self, d, x, y, w, h):
        d.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=self.CARD, outline=self.CARD_LINE, width=1)

    def b_stats(self, d, b, x, y, w, draw):
        cards = b["cards"]
        gap = 18
        ncol = max(1, min(len(cards), int((w + gap) // (250 + gap))))
        cw = (w - gap * (ncol - 1)) / ncol
        total = 0
        for r0 in range(0, len(cards), ncol):
            row = cards[r0:r0 + ncol]
            hs = []
            labs = [self.fit(c.get("label", ""), "r", 21, cw - 30, 18) for c in row]
            vals = [self.fit(c["value"], "b", 58, cw - 30, 30) for c in row]
            lab_h = 26 * max(len(ls) for _, ls in labs)
            val_h = max(70 if len(ls) == 1 else 36 * len(ls) for _, ls in vals)
            for c in row:
                sub_h = self.text_block(d, 0, 0, c.get("sub", ""), self.font("r", 19), cw - 52, None, 25, draw=False) \
                    if c.get("sub") else 0
                hs.append(24 + lab_h + 6 + val_h + (6 + sub_h if sub_h else 0) + 24)
            rh = max(hs)
            if draw:
                for k, c in enumerate(row):
                    tx = x + k * (cw + gap)
                    ty = y + total
                    d.rounded_rectangle([tx, ty, tx + cw, ty + rh], radius=10, fill=self.TILE)
                    inner = hs[k]
                    oy = ty + (rh - inner) / 2 + 24
                    (fl, ll), (fv, vl) = labs[k], vals[k]
                    for n, ln in enumerate(ll):
                        d.text((tx + 26, oy + 26 * n), ln, font=fl, fill=self.MUTED)
                    for n, ln in enumerate(vl):
                        d.text((tx + 26, oy + lab_h + 6 + 36 * n + (58 - fv.size if len(vl) == 1 else 0)), ln, font=fv,
                               fill=TONE.get(c.get("tone"), TONE[None]))
                    if c.get("sub"):
                        self.text_block(d, tx + 26, oy + lab_h + 6 + val_h + 6, c["sub"], self.font("r", 19),
                                        cw - 52, "#8a92a1", 25)
            total += rh + (gap if r0 + ncol < len(cards) else 0)
        return total

    def b_bars(self, d, b, x, y, w, draw):
        rows = b["rows"]
        vals = [float(r["value"]) for r in rows]
        lo, hi = min(0.0, *vals), max(0.0, *vals)
        span = (hi - lo) or 1.0
        disps = [str(r.get("display") or (fmt_pct(float(r["value"])) if b.get("unit", "%") == "%" else
                                          f"{float(r['value']):g}")) for r in rows]
        fl, fs, fv = self.font("sb", 26), self.font("r", 14), self.font("sb", 26)
        # the label and value columns widen for long text, up to a third and a quarter of the card
        lab_w = max(170, min(w * 0.34, max(max(fl.getlength(str(r["label"])), fs.getlength(str(r.get("sub") or "")))
                                           for r in rows)))
        val_w = max(140, min(w * 0.26, max(fv.getlength(t) for t in disps)))
        gap, rh, rgap = 18, 40, 16
        tx0 = x + lab_w + gap
        tw = w - lab_w - val_w - 2 * gap
        zx = tx0 + (0 - lo) / span * tw
        cy = y
        for r, disp in zip(rows, disps):
            v = float(r["value"])
            tone = r.get("tone") or tone_for(v)
            col = TONE[tone]
            sub = r.get("sub")
            fl, ll = self.fit(r["label"], "sb", 26, lab_w, 20)
            fv, vl = self.fit(disp, "sb", 26, val_w, 18)
            sl = self.wrap(sub, fs, lab_w) if sub else []
            h = max(rh + 26 * (len(ll) - 1) + 18 * len(sl), 32 * len(vl))
            if draw:
                for n, ln in enumerate(ll):
                    d.text((x, cy + (6 if not sub else 0) + 26 * n), ln, font=fl, fill="#c9ced8")
                for n, ln in enumerate(sl):
                    d.text((x, cy + 32 + 26 * (len(ll) - 1) + 18 * n), ln, font=fs, fill=self.DIM)
                bx0 = tx0 + (min(0.0, v) - lo) / span * tw
                bw = max(abs(v) / span * tw, 2)
                ty = cy + (h - 36) / 2
                d.rounded_rectangle([bx0, ty, bx0 + bw, ty + 36], radius=4, fill=col)
                d.rectangle([zx - 1, ty - 4, zx + 1, ty + 40], fill="#3a4150")
                for n, ln in enumerate(vl):
                    d.text((x + w - fv.getlength(ln), cy + (h - 32 * len(vl)) / 2 + 32 * n), ln, font=fv, fill=col)
            cy += h + rgap
        return cy - y - rgap

    def b_groups(self, d, b, x, y, w, draw):
        name_w, gap, cgap = 200, 18, 10
        fc, fb = self.font("r", 25), self.font("sb", 25)
        cx0, cw = x + name_w + gap, w - name_w - gap
        chip_h = 25 + 2 * 12
        cy = y
        for g in b["groups"]:
            chips = []
            fn, names = self.fit(g["name"], "sb", 23, name_w + 8, 18)
            for i in g["items"]:
                v = float(i["value"])
                lab, val = str(i["label"]), fmt_pct(v)
                room = cw - 40 - fc.getlength(val)
                while len(lab) > 1 and fb.getlength(lab) > room:  # a chip is one line: shorten the name
                    lab = lab.rstrip("…")[:-1].rstrip() + "…"
                cwid = 16 + fb.getlength(lab) + 8 + fc.getlength(val) + 16
                chips.append((lab, val, TONE[tone_for(v)], cwid))
            rows, cur, curw = [], [], 0
            for ch in chips:
                if cur and curw + cgap + ch[3] > cw:
                    rows.append(cur)
                    cur, curw = [], 0
                curw += (cgap if cur else 0) + ch[3]
                cur.append(ch)
            rows.append(cur)
            gh = max(len(rows) * chip_h + (len(rows) - 1) * cgap, 28 * len(names))
            if draw:
                for n, ln in enumerate(names):
                    d.text((x, cy + (gh - 28 * len(names)) / 2 + 28 * n), ln, font=fn, fill=self.MUTED)
                for ri, row in enumerate(rows):
                    px = cx0
                    py = cy + ri * (chip_h + cgap)
                    for lab, val, col, cwid in row:
                        d.rounded_rectangle([px, py, px + cwid, py + chip_h], radius=8, fill=self.TILE)
                        d.text((px + 16, py + 10), lab, font=fb, fill=self.TEXT)
                        d.text((px + 16 + fb.getlength(lab) + 8, py + 10), val, font=fc, fill=col)
                        px += cwid + cgap
            cy += gh + 18
        return cy - y - 18

    def b_table(self, d, b, x, y, w, draw):
        cols, rows = b["columns"], b["rows"]
        pad = 12
        for size in range(25, 19, -1):  # a table wider than its card: smaller text first ...
            fh, fr, fb = self.font("r", min(20, size)), self.font("r", size), self.font("sb", size)
            need = []
            for j, c in enumerate(cols):
                cell_w = [self.cell_text(d, 0, 0, r[j], fb if j == 0 else fr, None, draw=False) for r in rows]
                need.append(max([fh.getlength(str(c))] + cell_w) + 2 * pad)
            if sum(need) <= w:
                break
        extra = w - sum(need)
        if extra >= 0:
            widths = [n + extra * n / sum(need) for n in need]
        else:  # ... then wrapped cells: narrow columns keep their width, wide ones share what is left
            widths, left, room = [0.0] * len(need), sorted(range(len(need)), key=need.__getitem__), w
            while left:
                j = left.pop(0)
                widths[j] = min(need[j], room / (len(left) + 1))
                room -= widths[j]

        def lines(s, f, width):
            tag = f.size * 1.25 if str(s).startswith(tuple(TAG_DOT)) else 0
            room = width - 2 * pad + 0.01
            return ([str(s)] if self.cell_text(d, 0, 0, s, f, None, draw=False) <= room else self.wrap(s, f, room - tag)), tag

        lh = size + 5
        heads = [self.wrap(c, fh, widths[j] - 2 * pad + 0.01) for j, c in enumerate(cols)]
        cells = [[lines(c, fb if j == 0 else fr, widths[j]) for j, c in enumerate(r)] for r in rows]
        hh = 20 + 16 + 4 + 24 * (max(len(h) for h in heads) - 1)
        rhs = [25 + 22 + 4 + lh * (max(len(ls) for ls, _ in r) - 1) for r in cells]
        if draw:
            px = x
            for j, h in enumerate(heads):
                for n, ln in enumerate(h):
                    d.text((px + pad, y + 8 + 24 * n), ln, font=fh, fill=self.DIM)
                px += widths[j]
            d.line([x, y + hh, x + w, y + hh], fill="#2a303c", width=1)
            ry = y + hh
            for r, rc, rh in zip(rows, cells, rhs):
                px = x
                for j, (cell, (ls, tag)) in enumerate(zip(r, rc)):
                    s = str(cell)
                    col = TONE["up"] if s.startswith(("+", "▲")) else \
                        TONE["down"] if s.startswith(("−", "-", "▼")) else self.TEXT
                    for n, ln in enumerate(ls):
                        self.cell_text(d, px + pad + (tag if n else 0), ry + 11 + lh * n, ln, fb if j == 0 else fr, col)
                    px += widths[j]
                ry += rh
                d.line([x, ry, x + w, ry], fill="#1f242d", width=1)
        return hh + sum(rhs)

    def b_timeline(self, d, b, x, y, w, draw):
        when_w, dot_w, gap, lh = 250, 18, 18, 34
        fw, ft = self.font("sb", 26), self.font("r", 26)
        tx, tw = x + when_w + dot_w + 2 * gap, w - when_w - dot_w - 2 * gap
        cy = y
        for i in b["items"]:
            wl = self.wrap(str(i["when"]), fw, when_w)
            h = max(self.text_block(d, 0, 0, i["what"], ft, tw, None, lh, draw=False), len(wl) * lh)
            if draw:
                for n, wt in enumerate(wl):
                    d.text((x + when_w - fw.getlength(wt), cy + n * lh), wt, font=fw, fill="#7aa2ff")
                dx = x + when_w + gap
                d.ellipse([dx, cy + 10, dx + 13, cy + 23], fill=TONE.get(i.get("tone"), TONE["accent"]))
                self.text_block(d, tx, cy, i["what"], ft, tw, self.TEXT, lh)
            cy += h + 20
        return cy - y - 20

    def b_bullets(self, d, b, x, y, w, draw):
        dot = TONE.get(b.get("tone"), TONE["accent"])
        cy = y
        if b.get("title"):
            cy += self.block_title(d, x, cy, b["title"], w, dot if b.get("tone") else self.MUTED, draw)
        ft, lh = self.font("r", 26), 35
        for it in b["items"]:
            h = self.text_block(d, 0, 0, it, ft, w - 22, None, lh, draw=False)
            if draw:
                d.ellipse([x, cy + 13, x + 8, cy + 21], fill=dot)
                self.text_block(d, x + 22, cy, it, ft, w - 22, self.TEXT, lh)
            cy += h + 16
        return cy - y - 16

    def b_note(self, d, b, x, y, w, draw):
        return self.text_block(d, x, y, b["text"], self.font("r", 24), w, TONE.get(b.get("tone"), TONE[None]),
                               34, draw)

    # ---- slide
    def base(self, ep, seg, si):
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (W, H), self.BG)
        d = ImageDraw.Draw(im)
        label = "Cold open" if si == 0 and seg.get("cold_open", True) else f"Segment {si}"
        show = f"{ep.get('show', 'Market Close')} · {ep.get('session_label', ep.get('session_date', ''))}"
        fs = self.font("r", 20)
        d.text((1840 - fs.getlength(show), 37), show, font=fs, fill=self.FAINT)
        ft, tl = self.fit(f"{label}: {seg['title']}", "m", 24, 1720 - fs.getlength(show), 16)
        d.text((80, 34), tl[0] + ("…" if len(tl) > 1 else ""), font=ft, fill=self.MUTED)
        fh, hl = self.fit(seg.get("headline", seg["title"]), "sb", 44, 1760, 24, lines=2)
        for n, ln in enumerate(hl):
            d.text((80, 84 + n * (fh.size + 6)), ln, font=fh, fill=self.TEXT)
        if seg.get("subtitle"):
            fi, sl = self.fit(seg["subtitle"], "i", 24, 1760, 18)
            d.text((80, max(146, 84 + len(hl) * (fh.size + 6) + 6)), sl[0] + ("…" if len(sl) > 1 else ""), font=fi,
                   fill=self.MUTED)
        # grid
        ratios = {"1": [1], "2": [1, 1], "3": [1, 1, 1], "2-1": [2, 1], "1-2": [1, 2], "3-2": [3, 2]}[
            seg.get("layout", "1")]
        blocks = seg.get("blocks", [])
        gw = self.GX1 - self.GX0 - self.GAP * (len(ratios) - 1)
        widths = [gw * r / sum(ratios) for r in ratios]
        cy = self.GY0
        for r0 in range(0, len(blocks), len(ratios)):
            row = blocks[r0:r0 + len(ratios)]
            cx = self.GX0
            hs = []
            for k, b in enumerate(row):
                h = self.block(d, b, cx, cy, widths[k], draw=False)
                self.card(d, cx, cy, widths[k], h)
                self.block(d, b, cx, cy, widths[k], draw=True)
                hs.append(h)
                cx += widths[k] + self.GAP
            cy += max(hs) + self.GAP
        if cy - self.GAP > self.GY1 + 40:
            print(f"  warning: segment {si} content runs {cy - self.GAP - self.GY1:.0f}px past the slide area",
                  flush=True)
        foot = ep.get("footer", "")
        ff = self.font("r", 15)
        d.text((1840 - ff.getlength(foot), 1080 - 186 - 20), foot, font=ff, fill=self.FAINT)
        d.rectangle([0, 902, W, H], fill="#0a0c10")
        d.line([0, 902, W, 902], fill="#1f242d", width=1)
        return im

    def frame(self, base, who, color, text, prog):
        from PIL import ImageDraw
        im = base.copy()
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, int(W * prog / 100), 4], fill="#2fbf71")
        fw = self.font("b", 22)
        x = 80
        for ch in who:
            d.text((x, 936), ch, font=fw, fill=color)
            x += fw.getlength(ch) + 1.5
        z = 31
        while z > 18 and len(self.wrap(text, self.font("r", z), 1840 - 256)) * (z + 12) > 140:
            z -= 1
        self.text_block(d, 256, 930, text, self.font("r", z), 1840 - 256, "#f1f3f6", z + 12)
        return im


def draw_frames_pillow(ep, timeline, total, work: Path, only=None, fonts_cache=None):
    S = PilSlides(ensure_fonts(Path(fonts_cache or os.path.expanduser("~/.cache/market-podcast-fonts"))))
    hosts = list(ep["hosts"])
    frames, bases = [], {}
    for k, x in enumerate(timeline):
        if only is not None and k not in only:
            continue
        seg = ep["segments"][x["seg"]]
        line = seg["lines"][x["line"]]
        if x["seg"] not in bases:
            bases[x["seg"]] = S.base(ep, seg, x["seg"])
        color = HOST_COLOR[hosts.index(line["host"]) % len(HOST_COLOR)]
        im = S.frame(bases[x["seg"]], line["host"], color, line["text"], 100 * x["start"] / total)
        f = work / f"f{k:04d}.jpg"
        im.save(f, quality=92)
        frames.append(f)
    return frames


def draw_frames(ep, timeline, total, work: Path, only=None, engine="auto"):
    if engine == "pillow" or (engine == "auto" and not find_browser()):
        print("slides: drawn with Pillow (no browser needed)", flush=True)
        return draw_frames_pillow(ep, timeline, total, work, only)
    return draw_frames_browser(ep, timeline, total, work, only)


def draw_frames_browser(ep: dict, timeline: list, total: float, work: Path, only: set | None = None):
    from playwright.sync_api import sync_playwright
    hosts = list(ep["hosts"])
    exe = find_browser()
    print(f"slides: drawn in browser {exe or 'Playwright default'}", flush=True)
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
def ffmpeg_exe() -> str:
    """$FFMPEG, then ffmpeg on PATH, then the static build from `pip install imageio-ffmpeg`."""
    if os.environ.get("FFMPEG"):
        return os.environ["FFMPEG"]
    if shutil.which("ffmpeg"):
        return shutil.which("ffmpeg")
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        sys.exit("no ffmpeg: install one, or run: pip install imageio-ffmpeg")


def run(cmd):
    if cmd[0] == "ffmpeg":
        cmd = [ffmpeg_exe()] + cmd[1:]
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
    ap.add_argument("--engine", choices=["auto", "pillow", "browser"], default="pillow",
                    help="how slides are drawn: pillow (default, no browser), browser (Playwright + Chromium), "
                         "or auto (browser if one is installed, else pillow)")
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
        frames = draw_frames(ep, timeline, t, work, only=firsts, engine=a.engine)
        for f in frames:
            shutil.copy(f, out.parent / f"preview-{f.name}")
        print("previews:", [str(out.parent / f"preview-{f.name}") for f in frames])
        return

    print("synthesizing speech ...", flush=True)
    timeline, total = synthesize(ep, Path(a.models), work)
    print(f"audio {total/60:.1f} min; drawing {len(timeline)} frames ...", flush=True)
    print(f"ffmpeg: {ffmpeg_exe()}", flush=True)
    frames = draw_frames(ep, timeline, total, work, engine=a.engine)
    print("encoding ...", flush=True)
    encode(timeline, frames, total, work, out)
    (out.with_suffix(".timeline.json")).write_text(json.dumps(
        {"total": total, "lines": [{**x, "host": ep["segments"][x["seg"]]["lines"][x["line"]]["host"],
                                     "text": ep["segments"][x["seg"]]["lines"][x["line"]]["text"]}
                                    for x in timeline]}, indent=1))
    print(f"done: {out} ({total/60:.1f} min)")


if __name__ == "__main__":
    main()
