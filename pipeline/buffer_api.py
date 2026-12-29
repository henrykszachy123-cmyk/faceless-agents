"""Small Buffer API client: upload a video, schedule a post."""
import base64, json, os, urllib.error, urllib.request

CREATE = """mutation CreatePost($input: CreatePostInput!) {
  createPost(input: $input) {
    __typename
    ... on PostActionSuccess { post { id dueAt status channelService } }
    ... on MutationError { message }
  }
}"""


def _req(url, data, headers):
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def gql(key, query, variables=None):
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    code, raw = _req("https://api.buffer.com", body,
                     {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        return json.loads(raw)
    except Exception:
        return {"httpError": code, "body": raw.decode("utf-8", "replace")[:500]}


def upload_video(key, path, org_id):
    size = os.path.getsize(path)
    meta = "filename %s,organizationId %s" % (
        base64.b64encode(os.path.basename(path).encode()).decode(),
        base64.b64encode(org_id.encode()).decode())
    headers = {
        "Authorization": "Bearer " + key,
        "Tus-Resumable": "1.0.0",
        "Content-Type": "application/offset+octet-stream",
        "Upload-Length": str(size),
        "Upload-Metadata": meta,
    }
    with open(path, "rb") as f:
        data = f.read()
    code, raw = _req("https://uploads.buffer.com/uploads", data, headers)
    if code not in (200, 201):
        raise RuntimeError("upload failed http %s: %s" % (code, raw[:300].decode("utf-8", "replace")))
    res = json.loads(raw)
    if not res.get("id"):
        raise RuntimeError("upload response has no id: " + raw[:200].decode("utf-8", "replace"))
    return res["id"]


def post_input(channel_id, asset_id, due, text, platform, story, ycfg):
    if platform == "instagram":
        meta = {"instagram": {"type": "reel", "shouldShareToFeed": True, "isAiGenerated": True}}
    elif platform == "tiktok":
        meta = {"tiktok": {"isAiGenerated": True}}
    else:
        meta = {"youtube": {"type": "short", "title": story["title"],
                            "privacy": ycfg.get("privacy", "public"),
                            "madeForKids": False,
                            "categoryId": str(ycfg.get("categoryId", "24")),
                            "license": "youtube", "isAiGenerated": True}}
    return {
        "assets": [{"video": {"id": asset_id, "metadata": {"thumbnailOffset": 1500}}}],
        "channelId": channel_id,
        "text": text,
        "schedulingType": "automatic",
        "mode": "customScheduled",
        "dueAt": due,
        "aiAssisted": True,
        "metadata": meta,
    }
