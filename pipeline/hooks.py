#!/usr/bin/env python3
"""Hook designer + scorer for short true-story videos.

A hook is the big text on screen in the first ~4 seconds. It has 1 or 2 lines.
Use "|" for a line break, e.g. "SET ADRIFT IN A SMALL BOAT|6,700 KM TO SAFETY".

Each agent has a playbook (agents/<id>/playbook.json) with hook formulas and
attribute weights. A story can hold several hook variants in "hooks": [..].
pick_hook() scores every variant and returns the best one.

CLI:
  python3 pipeline/hooks.py <agent_id> <story.json> [more.json ...]
"""
import json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# attribute -> points. A playbook can override any weight.
WEIGHTS = {
    "number": 10,          # a concrete number (3,000 m / 127 HOURS / 13)
    "survival": 8,         # the impossible outcome (LIVED / SURVIVED / WALKED OUT)
    "danger": 8,           # the stakes (DIED / TRAPPED / ALONE / FLOODED)
    "unit": 6,             # scale (KM / M / DAYS / HOURS / YEARS)
    "contrast": 6,         # AND / BUT / SO joins the danger and the outcome
    "curiosity": 6,        # withheld reason (VOLUNTEERED / ON PURPOSE / WITHOUT / TO + verb)
    "person": 5,           # a clear human anchor (HE / SHE / THEY / name)
    "verb": 5,             # a strong active verb (FELL / SAILED / CUT / LANDED)
    "line_shape": 4,       # each line has 2-5 words and fits one line on screen
    "length": 8,           # 5-12 words in total
    "no_question": 5,      # a fact, not a question
    "readable": 4,         # short, common words (mean length <= 5.5 letters)
    "trend": 4,            # word from today's trend brief (max +8)
    "clickbait": -20,      # "YOU WON'T BELIEVE" style bait
    "filler": -5,          # VERY / RECENTLY / AMAZING ...
    "question": -12,       # a question mark
    "too_long": -10,       # more than 14 words
    "too_short": -6,       # 1-2 words
    "line_overflow": -4,   # a line is too long to read fast
    "hard_word": -5,       # mean word length > 7 letters
}

SURVIVAL = [
    "LIVED", "LIVE", "SURVIVED", "RESCUED", "SAVED", "MADE IT", "WALKED OUT",
    "WALKED BACK", "WALKED AWAY", "CAME UP", "GOT OUT", "ALL OUT", "OUT ALIVE",
    "STILL ALIVE", "LANDED", "ESCAPED", "ALL LIVED", "SURVIVOR",
]
DANGER = [
    "DIED", "DEAD", "KILLED", "TRAPPED", "BURIED", "ADRIFT", "ALONE", "FLOODED",
    "FROZEN", "SANK", "CRASHED", "FELL", "BURNED", "STRUCK", "DROPPED", "LOST",
    "MISSING", "CUT IT OFF", "REACTOR", "BOMB", "ATOMIC", "POISON", "DEADLIEST",
    "DROWNED", "ELECTROCUTED", "LIGHTNING", "SHARK", "AVALANCHE", "VOLCANO",
]
UNITS = re.compile(r"\b(\d[\d,\.]*\s*(KM|M|FT|MI|DAYS?|HOURS?|MINUTES?|SECONDS?|YEARS?|METRES?|KILOMETRES?)|"
                   r"(SECONDS?|MINUTES?|HOURS?|DAYS?|WEEKS?|MONTHS?|YEARS?))\b")
CURIOSITY = [
    "VOLUNTEERED", "ON PURPOSE", "WITHOUT", "NO ONE", "NOBODY", "NEVER", "ONLY",
    "REFUSED", "BROKE", "LIED", "HID", "SECRET", "WRONG", "MISTAKE", "FORGOT",
    "TO ENTER", "TO TELL", "TO SAVE", "TO FIND", "TO ESCAPE", "TO LIVE",
]
PERSON = ["HE", "SHE", "THEY", "HIM", "HER", "HIS", "THEIR", "THEM", "WE", "US"]
STRONG_VERBS = [
    "FELL", "WALKED", "SAILED", "RAN", "SWAM", "DROVE", "LANDED", "BROKE",
    "CUT", "JUMPED", "CLIMBED", "SURVIVED", "FOUGHT", "ESCAPED", "HID",
    "SAVED", "CARRIED", "ROWED", "FLEW", "RODE", "HELD", "KEPT", "FOUND",
    "BUILT", "CROSSED", "REACHED", "RETURNED", "CLUNG", "DUG", "PADDLED",
    "STRUCK", "SANK", "TRAPPED", "BURIED", "SET", "LED", "TOOK", "GAVE", "VOLUNTEERED", "ENTERED",
]
CLICKBAIT = [
    "YOU WON'T BELIEVE", "YOU WONT BELIEVE", "UNBELIEVABLE", "SHOCKING",
    "INSANE", "CRAZY", "GONE WRONG", "THIS IS WHY", "MUST SEE", "JAW",
    "WTF", "OMG", "POV", "NO WAY", "WAIT FOR IT", "YOU NEED TO SEE",
    "WILL BLOW YOUR MIND", "WHAT HAPPENS NEXT", "THE ENDING",
]
FILLER = [
    "VERY", "REALLY", "ACTUALLY", "RECENTLY", "AMAZING", "INCREDIBLE",
    "TOTALLY", "LITERALLY", "SUDDENLY", "BASICALLY", "SOMEHOW", "EXTREMELY",
]


def load_playbook(agent_id):
    p = os.path.join(ROOT, "agents", agent_id, "playbook.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {}


def trend_words(trends_path=None):
    """Read state/trends.json (written by pipeline/trends.py) if it exists."""
    p = trends_path or os.path.join(ROOT, "state", "trends.json")
    if not os.path.exists(p):
        return []
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return [w.upper() for w in d.get("hot_words", []) if len(w) > 2][:40]
    except Exception:
        return []


def normalize(hook):
    lines = [ln.strip().upper() for ln in str(hook).split("|") if ln.strip()]
    return "|".join(lines)


def score_hook(hook, weights=None, trends=None):
    """Score one hook. Returns (score, reasons)."""
    w = dict(WEIGHTS)
    if weights:
        w.update(weights)
    text = normalize(hook)
    flat = " ".join(text.split("|"))
    lines = text.split("|")
    words = [x for x in re.split(r"[^A-Z0-9']+", flat) if x]
    reasons = []
    s = 0.0

    def add(key, points, note):
        nonlocal s
        s += points
        reasons.append("%+d %s" % (points, note))

    if re.search(r"\d", flat):
        add("number", w["number"], "number")
    if any(k in flat for k in SURVIVAL):
        add("survival", w["survival"], "survival outcome")
    if any(k in flat for k in DANGER):
        add("danger", w["danger"], "danger / stakes")
    if UNITS.search(flat):
        add("unit", w["unit"], "scale unit")
    if re.search(r"\b(AND|BUT|SO)\b", flat) and (
            any(k in flat for k in SURVIVAL) or any(k in flat for k in DANGER)):
        add("contrast", w["contrast"], "contrast (AND/BUT twist)")
    if any(k in flat for k in CURIOSITY):
        add("curiosity", w["curiosity"], "curiosity gap")
    if any(x in PERSON for x in words) or any(len(x) > 2 and x[0].isupper() and x not in
                                              ("THE", "AND", "FOR", "WITH", "FROM", "THAT") for x in text.split("|")[0].split()):
        add("person", w["person"], "person anchor")
    if any(v in words for v in STRONG_VERBS):
        add("verb", w["verb"], "strong verb")

    # shape: 1-2 lines, each 2-5 words, fits on screen
    ok_shape = 1 <= len(lines) <= 2 and all(2 <= len(ln.split()) <= 5 for ln in lines)
    if ok_shape:
        add("line_shape", w["line_shape"], "line shape")
    if any(len(ln) > 30 for ln in lines):
        add("line_overflow", w["line_overflow"], "line too long")

    n = len(words)
    if 5 <= n <= 12:
        add("length", w["length"], "length %d words" % n)
    elif n > 14:
        add("too_long", w["too_long"], "too long (%d words)" % n)
    elif n < 3:
        add("too_short", w["too_short"], "too short (%d words)" % n)

    if "?" in flat:
        add("question", w["question"], "question mark")
    else:
        add("no_question", w["no_question"], "fact, not question")

    if words:
        mean_len = sum(len(x) for x in words) / len(words)
        if mean_len <= 5.5:
            add("readable", w["readable"], "short words")
        elif mean_len > 7:
            add("hard_word", w["hard_word"], "long words (%.1f)" % mean_len)

    for c in CLICKBAIT:
        if c in flat:
            add("clickbait", w["clickbait"], "clickbait: " + c)
    for f in FILLER:
        if f in words:
            add("filler", w["filler"], "filler: " + f)

    if trends:
        hits = [t for t in trends if t in words]
        if hits:
            add("trend", min(w["trend"] * len(hits), 8), "trend words: " + ", ".join(hits[:3]))

    return round(s, 1), reasons


def pick_hook(story, playbook=None, trends=None):
    """Choose the best hook for one story. Returns (hook, table)."""
    playbook = playbook or {}
    weights = playbook.get("weights")
    cands = []
    if story.get("hook"):
        cands.append(normalize(story["hook"]))
    for h in story.get("hooks", []) or []:
        h = normalize(h)
        if h and h not in cands:
            cands.append(h)
    if not cands:
        return "", []
    table = []
    for h in cands:
        sc, why = score_hook(h, weights, trends)
        table.append({"hook": h, "score": sc, "why": why})
    table.sort(key=lambda x: -x["score"])
    return table[0]["hook"], table


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    agent = argv[1]
    pb = load_playbook(agent)
    tr = trend_words()
    for p in argv[2:]:
        with open(p, encoding="utf-8") as f:
            st = json.load(f)
        best, table = pick_hook(st, pb, tr)
        print("== %s" % st.get("id", os.path.basename(p)))
        for row in table:
            mark = "*" if row["hook"] == best else " "
            print(" %s %5.1f  %s" % (mark, row["score"], row["hook"]))
            print("           " + "; ".join(row["why"][:6]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
