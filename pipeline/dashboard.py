#!/usr/bin/env python3
"""Build the static status dashboard: docs/index.html (served by GitHub Pages)."""
import datetime, glob, html, json, os
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TZ = ZoneInfo("Europe/Warsaw")
PLATFORMS = ["instagram", "tiktok", "youtube"]


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def fmt(iso):
    try:
        dt = datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S.000Z").replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(TZ).strftime("%a %d %b, %H:%M")
    except Exception:
        return iso or "?"


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    agents = []
    for p in sorted(glob.glob(os.path.join(ROOT, "agents", "*", "agent.json"))):
        cfg = read_json(p)
        if not cfg:
            continue
        d = os.path.dirname(p)
        aid = os.path.basename(d)
        state = read_json(os.path.join(ROOT, "state", aid + ".json"), {}) or {}
        queue = []
        for q in sorted(glob.glob(os.path.join(d, "queue", "*.json"))):
            st = read_json(q)
            if st:
                st.setdefault("id", os.path.splitext(os.path.basename(q))[0])
                queue.append(st)
        posts, scheduled_ids = [], set()
        for st in queue:
            e = state.get("stories", {}).get(st["id"], {})
            for ch, post in e.get("posts", {}).items():
                scheduled_ids.add((st["id"], ch))
                due = post.get("dueAt", "")
                try:
                    dt = datetime.datetime.strptime(due, "%Y-%m-%dT%H:%M:%S.000Z").replace(tzinfo=datetime.timezone.utc)
                    when = fmt(due)
                    past = dt < now
                except Exception:
                    when, past = due, False
                posts.append({"title": st.get("title", st["id"]), "ch": ch, "when": when,
                              "past": past, "id": post.get("id", ""), "due": due})
        posts.sort(key=lambda x: x["due"])
        agents.append({"id": aid, "cfg": cfg, "state": state, "queue": queue,
                       "posts": posts, "scheduled_ids": scheduled_ids})

    parts = ["""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Agent dashboard</title>
<style>
body{margin:0;background:#0f1117;color:#e8eaf0;font:15px/1.45 system-ui,Segoe UI,Roboto,Arial,sans-serif}
.wrap{max-width:1000px;margin:0 auto;padding:28px 18px 60px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:19px;margin:0}
.sub{color:#8b93a7;font-size:13px}
.card{background:#171a23;border:1px solid #262b38;border-radius:12px;padding:18px;margin:18px 0}
.row{display:flex;flex-wrap:wrap;gap:10px;align-items:baseline;justify-content:space-between}
.stats{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0 4px}
.stat{background:#1f2431;border-radius:8px;padding:8px 12px;font-size:13px}
.stat b{display:block;font-size:18px;color:#ffd400}
table{width:100%;border-collapse:collapse;margin-top:10px;font-size:14px}
th,td{text-align:left;padding:7px 8px;border-bottom:1px solid #262b38;vertical-align:top}
th{color:#8b93a7;font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
.ok{color:#5ad48a}.wait{color:#ffd400}.past{color:#8b93a7}
.tag{display:inline-block;font-size:11px;font-weight:700;padding:2px 7px;border-radius:5px;text-transform:uppercase}
.ig{background:#3b2350;color:#e2b8ff}.tt{background:#20323a;color:#8fe3ff}.yt{background:#3a2323;color:#ffb0b0}
pre{white-space:pre-wrap;font:12px/1.4 ui-monospace,Consolas,monospace;color:#9aa3b7;margin:10px 0 0;max-height:160px;overflow:auto}
.muted{color:#8b93a7}
.topbar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;margin-bottom:14px}
.brand{display:flex;align-items:center;gap:8px;font-weight:700;font-size:15px}
.brand .yt{display:inline-flex;align-items:center;gap:6px;background:#000;border:1px solid #333;border-radius:8px;padding:4px 10px}
.brand .yt span{color:#fff;font-weight:700;letter-spacing:-.3px}
nav a{color:#8fc2ff;text-decoration:none;margin-left:16px;font-size:14px}
nav a:hover{text-decoration:underline}
footer{margin-top:26px;padding-top:16px;border-top:1px solid #262b38;color:#8b93a7;font-size:13px}
footer a{color:#8fc2ff;text-decoration:none}
</style></head><body><div class="wrap">
<div class="topbar">
<span class="brand"><span class="yt"><svg width="30" height="21" viewBox="0 0 30 21" aria-label="YouTube"><rect width="30" height="21" rx="5" fill="#ff0000"/><path d="M12 6.2v8.6l7.4-4.3z" fill="#fff"/></svg><span>YouTube</span></span><span class="muted" style="font-weight:400">+ Instagram + TikTok</span></span>
<nav><a href="privacy.html">Privacy Policy</a><a href="terms.html">Terms of Service</a></nav>
</div>
<h1>Agent dashboard</h1>""",
             '<div class="sub">Updated %s UTC. This page is static. Refresh it after the daily run.</div>'
             % now.strftime("%Y-%m-%d %H:%M")]

    if not agents:
        parts.append('<div class="card">No agents yet.</div>')

    tr = read_json(os.path.join(ROOT, "state", "trends.json"), {}) or {}
    if tr.get("hot_words"):
        src = tr.get("sources", {})
        parts.append('<div class="card"><div class="row"><h2>Trend watch <span class="muted" style="font-weight:400">(hot words today)</span></h2>'
                     '<span class="sub">updated %s &middot; news: %d &middot; YouTube: %d</span></div>'
                     % (html.escape(str(tr.get("updated", "?"))), int(src.get("google_news_items", 0)), int(src.get("youtube_items", 0))))
        parts.append('<div class="stats">' + "".join('<div class="stat"><b>%s</b>%d</div>' % (html.escape(w), int(tr.get("scores", {}).get(w, 0))) for w in tr["hot_words"][:18]) + '</div>')
        parts.append('<div class="sub">Hooks that use a hot word get a small score bonus. No story fact changes.</div></div>')

    for a in agents:
        cfg, state = a["cfg"], a["state"]
        upcoming = [p for p in a["posts"] if not p["past"]]
        posted_before = len([p for p in a["posts"] if p["past"]])
        waiting = [st for st in a["queue"]
                   if any(ch not in state.get("stories", {}).get(st["id"], {}).get("posts", {})
                          for ch in PLATFORMS if cfg.get("buffer", {}).get(ch))]
        names = {"instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube"}
        short = {"instagram": "ig", "tiktok": "tt", "youtube": "yt"}
        last_run = state.get("last_run", "never")
        last_errors = state.get("last_errors", 0)
        parts.append('<div class="card"><div class="row"><h2>%s <span class="muted" style="font-weight:400">(%s)</span></h2>'
                     '<span class="sub">last run: %s %s</span></div>'
                     % (html.escape(cfg.get("name", a["id"])), html.escape(a["id"]), html.escape(last_run),
                        ('<span class="wait">&#8226; %d error(s)</span>' % last_errors) if last_errors else '<span class="ok">&#8226; OK</span>'))
        parts.append('<div class="stats">'
                     '<div class="stat"><b>%d</b>scheduled ahead</div>'
                     '<div class="stat"><b>%d</b>waiting in queue</div>'
                     '<div class="stat"><b>%d</b>posts made (in state)</div>'
                     '<div class="stat"><b>%s</b>voice</div></div>'
                     % (len(upcoming), len(waiting), posted_before + len(upcoming), html.escape(cfg.get("voice", "?"))))
        if upcoming:
            parts.append("<table><tr><th>When (Warsaw)</th><th>Video</th><th>Channel</th><th>Status</th></tr>")
            for p in upcoming:
                parts.append('<tr><td>%s</td><td>%s</td><td><span class="tag %s">%s</span></td><td class="ok">scheduled</td></tr>'
                             % (html.escape(p["when"]), html.escape(p["title"]), short.get(p["ch"], ""),
                                names.get(p["ch"], p["ch"])))
            parts.append("</table>")
        else:
            parts.append('<div class="sub" style="margin-top:10px">No scheduled posts ahead. Add story files to the queue.</div>')
        if waiting:
            parts.append('<div class="sub" style="margin-top:12px">Next in queue: %s</div>'
                         % ", ".join(html.escape(st.get("title", st["id"])) for st in waiting[:8]))
        if state.get("log"):
            parts.append("<pre>%s</pre>" % html.escape("\n".join(state["log"][-8:])))
        parts.append("</div>")

    parts.append('<footer>Faceless Agents Uploader uses YouTube API Services. By using this tool you agree to the <a href="https://www.youtube.com/t/terms">YouTube Terms of Service</a> and the <a href="https://policies.google.com/privacy">Google Privacy Policy</a>. <a href="privacy.html">Privacy Policy</a> &middot; <a href="terms.html">Terms of Service</a> &middot; <a href="https://myaccount.google.com/permissions">Remove Google access</a></footer>')
    parts.append("</div></body></html>")
    os.makedirs(os.path.join(ROOT, "docs"), exist_ok=True)
    with open(os.path.join(ROOT, "docs", "index.html"), "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    print("wrote docs/index.html (%d agents)" % len(agents))


if __name__ == "__main__":
    main()
