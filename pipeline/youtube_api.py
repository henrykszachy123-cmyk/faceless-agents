"""Direct upload to YouTube (Data API v3). Used instead of Buffer for YouTube.

Needs 3 environment values: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN.
One Google Cloud project can serve many channels: each channel needs its own
refresh token (from the Google account that owns that YouTube channel).
"""
import json, os, urllib.error, urllib.parse, urllib.request

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"


def configured():
    return all(os.environ.get(k, "").strip() for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))


def _err(e):
    try:
        raw = e.read().decode("utf-8", "replace")
    except Exception:
        raw = ""
    try:
        msg = json.loads(raw)["error"]["message"]
    except Exception:
        msg = raw[:400]
    return "http %s: %s" % (e.code, msg)


def access_token():
    body = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"].strip(),
        "client_secret": os.environ["YT_CLIENT_SECRET"].strip(),
        "refresh_token": os.environ["YT_REFRESH_TOKEN"].strip(),
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            res = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError("youtube token failed, " + _err(e))
    if not res.get("access_token"):
        raise RuntimeError("youtube token response has no access_token: " + json.dumps(res)[:200])
    return res["access_token"]


def upload(token, path, story, cfg, publish_at):
    """Upload one Short. publish_at = UTC time "...Z" or "".
    A future time means: upload private with publishAt. YouTube makes it public
    at that time by itself (no action from the user)."""
    ycfg = cfg.get("youtube", {})
    status = {
        "privacyStatus": ycfg.get("privacy", "public"),
        "selfDeclaredMadeForKids": False,
    }
    if ycfg.get("synthetic", True):
        status["containsSyntheticMedia"] = True  # AI voice disclosure
    if publish_at:
        status["privacyStatus"] = "private"
        status["publishAt"] = publish_at
    meta = {
        "snippet": {
            "title": (story.get("title") or story["id"])[:100],
            "description": (story.get("description") or "")[:4900],
            "categoryId": str(ycfg.get("categoryId", "24")),
        },
        "status": status,
    }
    size = os.path.getsize(path)
    req = urllib.request.Request(
        UPLOAD_URL + "?uploadType=resumable&part=snippet%2Cstatus",
        data=json.dumps(meta).encode(), method="POST",
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(size),
        })
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            up = r.headers.get("Location")
    except urllib.error.HTTPError as e:
        raise RuntimeError("youtube upload start failed, " + _err(e))
    if not up:
        raise RuntimeError("youtube upload start: no upload location")
    with open(path, "rb") as f:
        data = f.read()
    req = urllib.request.Request(up, data=data, method="PUT",
                                 headers={"Content-Type": "video/mp4", "Content-Length": str(size)})
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            res = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError("youtube upload failed, " + _err(e))
    vid = res.get("id")
    if not vid:
        raise RuntimeError("youtube upload response has no id: " + json.dumps(res)[:200])
    return vid
