#!/usr/bin/env python3
"""Trend watcher: collect hot words from free sources -> state/trends.json.

Sources:
- Google News RSS (free, no key).
- YouTube most popular videos (needs YT_API_KEY; skipped when missing).

pipeline/hooks.py reads hot_words and gives a small score bonus to hooks that
use a hot word. It never changes story facts.
"""
import datetime
import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "state", "trends.json")
UA = "Mozilla/5.0 (compatible; faceless-agents-trends/1.0)"

NEWS_QUERIES = [
    "survived true story",
    "near death survived",
    "trapped rescued",
    "record breaking survivor",
]

STOP = set("""
THE AND FOR WITH FROM THAT THIS HAVE HAS HAD BEEN WERE WAS ARE WILL INTO OVER
AFTER BEFORE THEIR THEY THEM THEN THAN WHEN WHAT WHO HOW WHY NOT BUT YOU YOUR
OUR OUT OFF ON IN AT TO OF AS BY IS IT ITS HE SHE HIS HER HIM ONE TWO THREE MAN
MEN WOMAN WOMEN PEOPLE PERSON YEAR YEARS DAY DAYS TIME TIMES LIFE LIVES WORLD NEW
OLD FIRST LAST MORE MOST SOME ALL CAN COULD WOULD SHOULD MAY MIGHT MUST SAYS SAID
TELL TOLD ABOUT ALSO JUST LIKE EVEN STILL BACK DOWN UP THROUGH AGAIN VERY ONLY
OWN SAME SUCH HERE THERE WHERE WHICH WHILE BECAUSE HOWEVER VIDEO VIDEOS NEWS LIVE
WATCH SHORT SHORTS STORY STORIES TRUE REAL TODAY WEEK MONTH FOUND REPORT REPORTS
UPDATE BREAKING LATEST OFFICIAL OFFICIALS POLICE COURT CASE MINUTES HOURS MILES
FEET METERS KILOMETERS KIDS DESPITE AGAINST AMONG UNDER OVER BEING DOES DID DON
WHY YET NOW GET GOT MAKE MADE TAKE TOOK SEE SEEN LOOK LOOKS WAY WAYS
SHIN TENSEI MEGAMI NETFLIX REVIEW REVIEWS MAGAZINE BREAKER BEHIND SEASON
EPISODE STREAM MOVIE FILM MUSIC ALBUM GAME GAMES ANIME MANGA TRAILER
""".split())


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def words(text):
    return [w.upper() for w in re.findall(r"[A-Za-z]{4,}", text) if w.upper() not in STOP]


def news_titles():
    titles = []
    for i, q in enumerate(NEWS_QUERIES):
        if i:
            time.sleep(1.5)
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"})
        root = None
        for attempt in range(2):
            try:
                root = ET.fromstring(fetch(url))
                break
            except Exception as e:
                print("news skip:", q, e)
                time.sleep(3)
        if root is None:
            continue
        for it in root.iter("item"):
            t = (it.findtext("title") or "").strip()
            if t:
                titles.append(t)
    return titles


def youtube_titles(key):
    titles = []
    for region in ("US", "PL"):
        url = "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode(
            {"part": "snippet", "chart": "mostPopular", "maxResults": 50,
             "regionCode": region, "key": key})
        try:
            d = json.loads(fetch(url))
        except Exception as e:
            print("youtube skip:", region, e)
            continue
        for it in d.get("items", []):
            t = it.get("snippet", {}).get("title", "")
            if t:
                titles.append(t)
    return titles


def count(titles):
    c = {}
    for t in titles:
        for w in set(words(t)):
            c[w] = c.get(w, 0) + 1
    return c


def main():
    news = news_titles()
    nc = count(news)
    key = os.environ.get("YT_API_KEY", "").strip()
    yt = youtube_titles(key) if key else []
    yc = count(yt)
    score = {}
    for w, n in nc.items():
        if n >= 2:
            score[w] = score.get(w, 0) + 2 * n
    for w, n in yc.items():
        score[w] = score.get(w, 0) + 4 * n
    ranked = sorted(score.items(), key=lambda x: (-x[1], x[0]))[:30]
    hot = [w for w, _ in ranked]
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = {
        "updated": now,
        "hot_words": hot,
        "scores": dict(ranked),
        "sources": {"google_news_items": len(news), "youtube_items": len(yt)},
        "youtube": bool(key),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    print("trends: %d hot words from %d news + %d youtube titles" % (len(hot), len(news), len(yt)))
    print("hot:", ", ".join(hot[:20]))


if __name__ == "__main__":
    main()
