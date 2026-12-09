import json, subprocess
D = {d: json.loads(subprocess.check_output(["git","-C","/home/claude/market-closes","show",f"origin/main:data/{d}.json"]))
     for d in ("2026-12-07","2026-12-08")}
T7, T8 = D["2026-12-07"]["tickers"], D["2026-12-08"]["tickers"]
p7 = lambda s: T7[s]["pct"]; p8 = lambda s: T8[s]["pct"]
pct = lambda v: f"{v:+.1f}%".replace("-", "−")
assert round(p7("TSLA"),1) == -10.4 and round(p8("SPCX"),1) == 5.4 and round(p7("NVDA"),1) == -5.7

ep = {
 "show": "Market Close", "session_date": "2026-12-08",
 "session_label": "Tue Dec 8, 2026",
 "hosts": {"ALEX": "af_heart", "JORDAN": "af_bella"}, "speed": 1.0,
 "footer": "Prices: closes file (Yahoo Finance), 38 of 38 · Analysis only — no recommendation, target or rating",
 "segments": [
  {"title": "Tonight", "headline": "Tesla's deal is dead. Broadcom's test is tomorrow.",
   "layout": "2",
   "blocks": [
     {"type": "stats", "cards": [
        {"label": "Tesla, Monday", "value": pct(p7('TSLA')), "sub": "SpaceX merger talks ended", "tone": "down"},
        {"label": "Nvidia, Monday", "value": pct(p7('NVDA')), "sub": "quarterly report delayed", "tone": "down"}]},
     {"type": "timeline", "title": "Wednesday", "items": [
        {"when": "Afternoon", "what": "Fed rate decision", "tone": "warn"},
        {"when": "Due", "what": "Nvidia's delayed 10-Q", "tone": "warn"},
        {"when": "After close", "what": "Broadcom earnings", "tone": "warn"}]}],
   "lines": [
     {"host": "ALEX", "text": "Tesla lost about a tenth of its value on Monday because of a filing that was one paragraph long.",
      "say": "Tesla lost about a tenth of its value on Monday, because of a filing that was one paragraph long."},
     {"host": "JORDAN", "text": "And tomorrow Broadcom has to show that the Google scare from last month was overblown. Same day the Fed decides, same day Nvidia's late quarterly report is due."},
     {"host": "ALEX", "text": "So today was the calm before that. Let's do Tesla first, then what to listen for tomorrow.", "pause": 0.9}]},

  {"title": "Tesla", "headline": "The SpaceX merger is off, and Tesla still owns SpaceX shares",
   "subtitle": "One-paragraph 8-K on Monday; no press release",
   "layout": "3-2",
   "blocks": [
     {"type": "timeline", "items": [
        {"when": "Mon morning", "what": "8-K: merger talks ended; no agreement on terms, including valuation", "tone": "down"},
        {"when": "Mon close", "what": f"Tesla closes {pct(p7('TSLA'))}", "tone": "down"},
        {"when": "Tue close", "what": f"Tesla {pct(p8('TSLA'))}; SpaceX {pct(p8('SPCX'))}", "tone": "warn"},
        {"when": "Tue after close", "what": "Last 180-day SpaceX lockup ends: ~798M shares, ~6% of SpaceX, can be sold"},
        {"when": "Dec 15", "what": "EU committee vote on Tesla's supervised self-driving"}]},
     {"type": "bullets", "title": "What it means for you", "tone": "accent", "items": [
        "My read: part of Tesla's price was a bet on the deal",
        "Tesla's own SpaceX stake comes free of IPO sale limits this month",
        "SpaceX's price now feeds Tesla's quarterly results directly"]}],
   "lines": [
     {"host": "JORDAN", "text": "Okay, Tesla. What actually happened Monday?"},
     {"host": "ALEX", "text": "Monday morning Tesla filed an 8-K, basically one paragraph, no press release, saying the merger talks with SpaceX were over. Reports say the two sides couldn't agree on terms, including valuation.",
      "say": "Monday morning Tesla filed an eight K. Basically one paragraph, no press release, saying the merger talks with SpaceX were over. Reports say the two sides couldn't agree on terms, including the valuation."},
     {"host": "JORDAN", "text": "And Musk sits on both sides of that table.", "speed": 1.05},
     {"host": "ALEX", "text": "Which is why he recused himself from the negotiations. The stock closed down a bit over 10% Monday, and slipped another 1% today.",
      "say": "Which is why he recused himself from the negotiations. The stock closed down a bit over ten percent on Monday, and it slipped about another one percent today."},
     {"host": "JORDAN", "text": "Here's the part I find interesting. Tesla still owns a slice of SpaceX, and according to Tesla's own quarterly report, the sale limits on those shares run out this month."},
     {"host": "ALEX", "text": "Right, and the timing is busy. SpaceX's last big batch of insider shares, about 800 million, roughly 6% of the company, became sellable after today's close.",
      "say": "Right, and the timing is busy. SpaceX's last big batch of insider shares, about eight hundred million of them, roughly six percent of the company, became sellable after today's close."},
     {"host": "JORDAN", "text": "Yet SpaceX stock rose more than 5% today, into that unlock. I couldn't find a stated reason for it.",
      "say": "And yet SpaceX stock rose more than five percent today, right into that unlock. I couldn't find a stated reason for it."},
     {"host": "ALEX", "text": "So my read: with the merger off, the question for Tesla shifts back to its own story. The next date there is December 15th, when an EU committee votes on its supervised self-driving system.",
      "say": "So, my read: with the merger off, the question for Tesla shifts back to its own story. The next date there is December fifteenth, when an E U committee votes on its supervised self-driving system.", "pause": 0.9}]},

  {"title": "Broadcom", "headline": "Broadcom reports tomorrow with the Google question still open",
   "subtitle": "Arista investors should listen to this call too",
   "layout": "2",
   "blocks": [
     {"type": "stats", "cards": [
        {"label": "AI chip revenue guide", "value": "$21.7B", "sub": "this quarter; ~3.4× a year ago", "tone": "accent"},
        {"label": "Adjusted gross margin", "value": "75%", "sub": "down from 77.1% the quarter before", "tone": "warn"}]},
     {"type": "bullets", "title": "Listen for", "tone": "warn", "items": [
        "AI revenue against the $21.7B guide, and next quarter's forecast",
        "Anything on Google: a Nov 20 analyst report said one chip line's 2027 orders were cut ~20%. Neither company confirmed it",
        "Margins: they slipped last quarter; which way now?",
        "Switch silicon demand: the read-through for Arista"]}],
   "lines": [
     {"host": "JORDAN", "text": "Broadcom reports after the close tomorrow. What's the setup?"},
     {"host": "ALEX", "text": "Last quarter Broadcom guided to about $21.7 billion of AI chip revenue for this quarter. That's more than three times a year ago.",
      "say": "Last quarter, Broadcom guided to about twenty-one point seven billion dollars of AI chip revenue for this quarter. That's more than three times what it was a year ago."},
     {"host": "JORDAN", "text": "And then November 20th happened.", "speed": 1.05},
     {"host": "ALEX", "text": "Yeah. An analyst, Ming-Chi Kuo, reported that Google cut its 2027 orders for one Broadcom-designed chip line by about 20%. Neither company confirmed it, and the stock fell more than 12% that day.",
      "say": "Yeah. An analyst, Ming-Chi Kuo, reported that Google had cut its twenty twenty-seven orders for one Broadcom-designed chip line, by about twenty percent. Neither company confirmed it, and the stock fell more than twelve percent that day."},
     {"host": "JORDAN", "text": "So the number matters less than the outlook, and whether they say anything about Google."},
     {"host": "ALEX", "text": "Exactly. And watch the margin line too. It slipped from about 77% to 75% last quarter, and analysts are watching which way it goes next.",
      "say": "Exactly. And watch the margin line too. It slipped from about seventy-seven percent to seventy-five last quarter, and analysts are watching which way it goes next."},
     {"host": "JORDAN", "text": "And for you specifically, this call is also an Arista event. Whatever Broadcom says about demand for its switch chips is the closest read you'll get on Arista before Arista reports in February."},
     {"host": "ALEX", "text": "That's the line I'd listen for, honestly. More than the headline number.", "pause": 0.9}]},

  {"title": "Nvidia", "headline": "Nvidia's late filing lands the same day",
   "subtitle": "It weighs on SMH: Nvidia is about a fifth of the fund",
   "blocks": [{"type": "stats", "cards": [
        {"label": "Nvidia, Monday", "value": pct(p7('NVDA')), "sub": "after delaying its 10-Q", "tone": "down"},
        {"label": "Nvidia, today", "value": pct(p8('NVDA')), "sub": "drifting lower", "tone": "flat" if abs(p8('NVDA')) < 1 else "down"},
        {"label": "10-Q deadline", "value": "Wed", "sub": "after Monday's delay", "tone": "warn"}]}],
   "lines": [
     {"host": "JORDAN", "text": "Quick one on Nvidia, because it's about a fifth of your SMH fund. It fell almost 6% Monday after delaying its quarterly report, and its 10-Q is due tomorrow.",
      "say": "Quick one on Nvidia, because it's about a fifth of your S M H fund. It fell almost six percent on Monday after delaying its quarterly report, and that report is now due tomorrow."},
     {"host": "ALEX", "text": "What matters is whether the filing restates any numbers, or just adds new risk language. Those are very different outcomes.", "pause": 0.9}]},

  {"title": "Your holdings today", "headline": "A quiet day for what you own",
   "subtitle": "No company news behind today's moves",
   "layout": "3-2",
   "blocks": [
     {"type": "bars", "title": "Today's move", "rows": [
        {"label": s, "value": p8(s)} for s in ["AMZN", "ANET", "SCHG", "AVGO", "VOO", "SMH", "TSLA", "GOOG"]]},
     {"type": "bullets", "title": "Elsewhere", "tone": "up", "items": [
        f"Software rallied: Microsoft {pct(p8('MSFT'))}, Cadence {pct(p8('CDNS'))}, CrowdStrike {pct(p8('CRWD'))}",
        "No single catalyst found for it",
        "US exchanges started 23-hour trading on Sunday night"]}],
   "lines": [
     {"host": "JORDAN", "text": "Today, for your holdings, was quiet. Amazon and Arista rose a little over 1%. Alphabet slipped about 1.4%. I found no company news behind any of it.",
      "say": "Today, for your holdings, was quiet. Amazon and Arista rose a little over one percent. Alphabet slipped about one point four. I found no company news behind any of it."},
     {"host": "ALEX", "text": "The real action was in software. Microsoft was up 4%, Cadence almost 6%. Again, no single catalyst I could pin down.",
      "say": "The real action was in software. Microsoft was up four percent, Cadence almost six. Again, no single catalyst I could pin down."},
     {"host": "JORDAN", "text": "One more thing that's new this week: US exchanges started trading 23 hours a day on Sunday night. So Broadcom's reaction tomorrow won't stop at 8 PM.",
      "say": "One more thing that's new this week. U S exchanges started trading twenty-three hours a day on Sunday night. So Broadcom's reaction tomorrow won't stop at eight PM."},
     {"host": "ALEX", "text": "That's my inference on what it means for after-hours, but the start date is straight from the AP.", "pause": 0.9}]},

  {"title": "Tomorrow", "headline": "Three things on Wednesday",
   "blocks": [{"type": "timeline", "items": [
        {"when": "Afternoon", "what": "Fed rate decision and outlook", "tone": "warn"},
        {"when": "Wednesday", "what": "Nvidia 10-Q: a restatement, or only new risk language?", "tone": "warn"},
        {"when": "After close", "what": "Broadcom: AI outlook, Google, margins, switch demand for Arista", "tone": "warn"},
        {"when": "Dec 15", "what": "EU vote on Tesla's supervised self-driving"}]}],
   "lines": [
     {"host": "ALEX", "text": "So, tomorrow. The Fed in the afternoon. Nvidia's filing. And Broadcom after the close."},
     {"host": "JORDAN", "text": "If you only catch one thing, make it Broadcom's outlook and what it says about switch chips. That's the one that touches two of your holdings at once."},
     {"host": "ALEX", "text": "That's it for Tuesday. Analysis only, no recommendations. Sources are on the last slide."}]},

  {"title": "Sources", "headline": "Sources",
   "blocks": [{"type": "bullets", "items": [
        "Prices: market-closes file for Dec 7 and Dec 8 (Yahoo Finance; all 38 dated the session)",
        "Tesla 8-K and reaction: Panda Forecast, Brisk Markets, Crypto Briefing (Dec 7); Tesla's SpaceX stake: Gotrade citing Tesla's 10-Q",
        "SpaceX lockup: TIKR (Nov 18), The Motley Fool via Mitrade (Dec 4). EU vote: Stocktwits",
        "Broadcom: The Motley Fool / Nasdaq (Dec 2), Morningstar (date and estimate)",
        "Nvidia Monday and 23-hour trading: AP (Dec 7)",
        "'Two of your holdings', 'my read' and the after-hours point are Claude's inferences"]}],
   "lines": [{"host": "JORDAN", "text": "See you tomorrow, after Broadcom."}]}]}
json.dump(ep, open("episode-2026-12-08.json","w"), ensure_ascii=False, indent=1)
words = sum(len((l.get("say") or l["text"]).split()) for s in ep["segments"] for l in s["lines"])
print("lines", sum(len(s["lines"]) for s in ep["segments"]), "words", words, "≈ min", round(words/150,1))
