# podcast

Turns an episode script (JSON) into a narrated 1080p MP4: two synthesized hosts (Kokoro, open weights from GitHub), dark data slides, burnt-in captions, a progress line, loudness normalized to −16 LUFS.

## Setup (once per machine)

```
pip install kokoro-onnx soundfile                       # add --break-system-packages if pip asks
python3 -c "import playwright" 2>/dev/null || pip install playwright
# needs ffmpeg and a Chrome/Chromium. The script finds one on its own: $CHROME, then browsers
# preinstalled under $PLAYWRIGHT_BROWSERS_PATH or /opt/pw-browsers (any build), then PATH.
# Don't upgrade an installed playwright or run `playwright install`: a newer playwright looks for a
# newer browser build than the one on the machine, and its download hosts may be blocked.
```

The voice model (~350 MB) downloads from GitHub on first run into `~/.cache/kokoro` (or `--models DIR`).

## Run

```
python render_episode.py episode.json out.mp4             # full render
python render_episode.py episode.json out.mp4 --frames-only  # one still per segment, to look at first
```

Speed on 2 CPU cores: about 1 minute of rendering per minute of episode, almost all of it speech synthesis. A `out.timeline.json` with every line's start and end is written next to the video.

## Episode format

```json
{
  "show": "Market Close",
  "session_label": "Mon Dec 7, 2026 · 4:00 PM ET closes · Normal day",
  "hosts": {"JORDAN": "am_michael", "ALEX": "af_heart"},
  "footer": "Closes: closes file · † single source · Analysis only",
  "segments": [
    {"title": "Cold open", "headline": "A declarative sentence", "subtitle": "optional claim",
     "layout": "1",
     "blocks": [{"type": "stats", "cards": [{"label": "S&P 500", "value": "7,300.10", "sub": "+0.20%", "tone": "up"}]}],
     "lines": [{"host": "JORDAN", "text": "The S&P 500 rose 0.2%.", "say": "The S and P five hundred rose zero point two percent."}]}
  ]
}
```

- `text` is the caption; `say` is what the voice reads. Give `say` for any line with numbers, tickers or symbols: spell numbers out, spell tickers letter by letter where they aren't words ("S M H").
- `layout`: `1`, `2`, `3`, `2-1`, `1-2`, `3-2` (column ratios). With `1`, blocks stack.
- Block types: `stats`, `bars` (signed values, zero axis), `groups` (chips per group), `table`, `timeline`, `bullets`, `note`. Tones: `up`, `down`, `flat`, `accent`, `warn`. See the docstring in `render_episode.py`.
- Voices: any Kokoro voice name, e.g. `am_michael`, `af_heart`, `am_adam`, `af_bella`, `bm_george`.
