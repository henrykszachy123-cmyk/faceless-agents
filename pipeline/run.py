#!/usr/bin/env python3
"""Daily runner for one content agent.

  python3 pipeline/run.py <agent_id>          build + schedule posts (used by GitHub Actions)
  python3 pipeline/run.py --test <story.json> [--out file.mp4]   build one video, no posting

A story is one JSON file in agents/<agent>/queue/. It holds the whole creative
work: script, photo list (Wikimedia Commons titles), scene plan, hook, title,
caption and description. The runner only does mechanical work:
download photos -> edge-tts voice -> subtitles -> ffmpeg video -> Buffer schedule.
"""
import datetime, json, os, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request, wave
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import buffer_api  # noqa: E402
import youtube_api  # noqa: E402
import hooks  # noqa: E402

UA = {"User-Agent": "FacelessAgentBot/1.0 (video build)"}
PLATFORMS = ["instagram", "tiktok", "youtube"]
_last_dl = 0.0  # time of the last Wikimedia request (keep a slow, polite pace)


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)


def log(state, msg):
    line = now_utc().strftime("%Y-%m-%d %H:%MZ ") + msg
    print(line, flush=True)
    state.setdefault("log", []).append(line)
    state["log"] = state["log"][-60:]


def state_path(agent_id):
    return os.path.join(ROOT, "state", agent_id + ".json")


def save_state(agent_id, state):
    os.makedirs(os.path.join(ROOT, "state"), exist_ok=True)
    p = state_path(agent_id)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1, ensure_ascii=False)
    os.replace(tmp, p)


def load_state(agent_id):
    p = state_path(agent_id)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            st = json.load(f)
        st.setdefault("slots", {})
        st.setdefault("stories", {})
        st.setdefault("log", [])
        return st
    return {"slots": {}, "stories": {}, "log": [], "last_run": ""}


# ---------------------------------------------------------------- photos

def download_photo(title, workdir, idx):
    base = title[5:] if title.lower().startswith("file:") else title
    ext = os.path.splitext(base)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        ext = ".jpg"
    dst = os.path.join(workdir, "p%02d%s" % (idx, ext))
    if os.path.exists(dst) and os.path.getsize(dst) > 5000:
        return dst
    url = ("https://commons.wikimedia.org/wiki/Special:FilePath/"
           + urllib.parse.quote(base) + "?width=1800")
    last = ""
    global _last_dl
    for attempt in range(6):
        wait = 4.0 - (time.time() - _last_dl)
        if wait > 0:
            time.sleep(wait)
        try:
            _last_dl = time.time()
            data = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90).read()
            if len(data) > 5000:
                with open(dst, "wb") as f:
                    f.write(data)
                time.sleep(4.0)
                return dst
            last = "file too small (%d bytes)" % len(data)
        except urllib.error.HTTPError as e:
            last = str(e)
            if e.code == 429:
                # Wikimedia throttles bursts: wait longer before the next try
                pause = 20.0 + attempt * 15.0
                try:
                    pause = max(pause, float(e.headers.get("Retry-After") or 0))
                except Exception:
                    pass
                print("photo 429, wait %.0fs: %s" % (pause, title), flush=True)
                time.sleep(pause)
                continue
        except Exception as e:
            last = str(e)
        print("photo retry:", title, last, flush=True)
        time.sleep(8 + attempt * 8)
    raise RuntimeError("photo download failed: %s (%s)" % (title, last))


# ---------------------------------------------------------------- voice + subs

def find_edge():
    cands = [os.environ.get("EDGE_TTS_BIN"), shutil.which("edge-tts"), "/tmp/venv/bin/edge-tts"]
    for c in cands:
        if c and os.path.exists(c):
            return c
    raise RuntimeError("edge-tts not found (pip install edge-tts)")


def find_piper():
    cands = [os.environ.get("PIPER_BIN"), shutil.which("piper"), "/tmp/venv/bin/piper", "/tmp/pv/bin/piper"]
    for c in cands:
        if c and os.path.exists(c):
            return c
    raise RuntimeError("piper not found (pip install piper-tts)")


PIPER_DIR = os.environ.get("PIPER_DIR") or "/tmp/piper"
PIPER_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"


def piper_model(voice):
    """Local free voice (Piper). Downloads the model once per run. No online service,
    so no IP blocks. voice id like en_US-ryan-high."""
    lang, name, qual = voice.split("-")
    os.makedirs(PIPER_DIR, exist_ok=True)
    onnx = os.path.join(PIPER_DIR, voice + ".onnx")
    cfgp = os.path.join(PIPER_DIR, voice + ".onnx.json")
    rel = "%s/%s/%s/%s/%s" % (lang.split("_")[0], lang, name, qual, voice)
    for src, dst in ((rel + ".onnx", onnx), (rel + ".onnx.json", cfgp)):
        if os.path.exists(dst) and os.path.getsize(dst) > 1000:
            continue
        last = ""
        for _ in range(4):
            try:
                with urllib.request.urlopen(urllib.request.Request(PIPER_URL + src, headers=UA), timeout=300) as r, open(dst + ".part", "wb") as f:
                    shutil.copyfileobj(r, f)
                os.replace(dst + ".part", dst)
                break
            except Exception as e:
                last = str(e)
                print("piper model retry:", src, last, flush=True)
                time.sleep(6)
        else:
            raise RuntimeError("piper model download failed: %s (%s)" % (src, last))
    return onnx, cfgp


def tts_piper(text, voice, rate, out_wav):
    onnx, cfgp = piper_model(voice)
    try:
        speed = float(rate.replace("%", ""))
    except Exception:
        speed = -2.0
    length_scale = 1.0 - speed / 100.0  # -2% -> 1.02 (slower)
    cmd = [find_piper(), "-m", onnx, "-c", cfgp, "--length-scale", "%.3f" % length_scale, "-f", out_wav]
    for attempt in range(3):
        r = subprocess.run(cmd, input=text, capture_output=True, text=True, timeout=180)
        if r.returncode == 0 and os.path.exists(out_wav) and os.path.getsize(out_wav) > 2000:
            return
        print("piper retry (%d): %s | %s" % (attempt + 1, text[:36], (r.stderr or "")[-120:]), flush=True)
        time.sleep(3)
    raise RuntimeError("local voice failed for sentence: " + text[:60])


GAP = 0.18  # pause between sentences (seconds)


def tts_chunk(text, voice, rate, out_mp3):
    """One short edge-tts request. Short text does not drop the connection.
    The free voice service sometimes closes the socket (1006), so try again with backoff."""
    cmd = [find_edge(), "--voice", voice, "--rate=" + rate, "--text", text, "--write-media", out_mp3]
    last = ""
    for attempt in range(9):
        if os.path.exists(out_mp3):
            os.remove(out_mp3)
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            if r.returncode == 0 and os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 2000:
                return
            last = (r.stderr or r.stdout)[-160:].replace("\n", " ")
        except subprocess.TimeoutExpired:
            last = "timeout"
        print("voice retry (%d): %s | %s" % (attempt + 1, text[:36], last), flush=True)
        time.sleep(5 + attempt * 5)
    raise RuntimeError("voice failed for sentence: " + text[:60] + " | " + last)


def make_voice(script, voice, rate, workdir, engine="edge"):
    """Make the voice sentence by sentence. Returns (wav path, [[start, end, text], ...]).
    Decoding to PCM gives exact sentence times for the captions.
    engine: "piper" = local free voice (reliable), "edge" = online free voice."""
    FR = 48000
    out = os.path.join(workdir, "voice.wav")
    sents, silence = [], b"\x00\x00" * int(GAP * FR)
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(FR)
        pos = 0
        for i, s in enumerate(script):
            src = os.path.join(workdir, "v%02d.mp3" % i)
            wav = os.path.join(workdir, "v%02d.wav" % i)
            if engine == "piper":
                src = os.path.join(workdir, "v%02d_raw.wav" % i)
                tts_piper(s, voice, rate, src)
            else:
                tts_chunk(s, voice, rate, src)
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-ar", str(FR), "-ac", "1", wav],
                               capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError("voice decode failed: " + r.stderr[-200:])
            with wave.open(wav, "rb") as v:
                frames = v.readframes(v.getnframes())
                n = len(frames) // 2
            a = pos / FR
            b = (pos + n) / FR
            sents.append([a, b, s])
            w.writeframes(frames)
            w.writeframes(silence)
            pos += n + int(GAP * FR)
            time.sleep(0.7)
    return out, sents


# ---------------------------------------------------------------- video

def make_cfg(name, story, sents, photo_paths, workdir, voice_mp3, out_mp4):
    sents[0][0] = max(0.10, sents[0][0])
    for i in range(1, len(sents)):
        if sents[i][0] < sents[i - 1][1]:
            sents[i][0] = sents[i - 1][1]
    voice_end = sents[-1][1] + 0.06
    tail = story.get("tail", 3.0)
    sc = []
    for ph, a, b in story["scenes"]:
        t0 = sents[a - 1][0]
        t1 = sents[b - 1][1] if b < len(sents) else voice_end
        sc.append([photo_paths[ph], round(t0, 3), round(t1, 3)])
    cfg = {
        "name": name, "out": out_mp4, "voice": voice_mp3,
        "music": os.path.join(ROOT, "assets", "bed.mp3"),
        "duration": round(voice_end + tail, 2), "voice_end": round(voice_end, 3),
        "music_vol": 0.15, "hook": [0.0, 4.0, story["hook"]] if story.get("hook") else None,
        "chip": story.get("chip"),
        "endcard": story.get("endcard"), "scenes": sc,
        "sentences": [[round(a, 2), round(b, 2), t] for a, b, t in sents],
        "force": False,
    }
    p = os.path.join(workdir, "cfg.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1)
    return p


def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except Exception:
        return 0.0


def build_story(story, vcfg, workdir, out_mp4):
    os.makedirs(workdir, exist_ok=True)
    photos = [download_photo(t, workdir, i) for i, t in enumerate(story["photos"])]
    wav, sents = make_voice(story["script"], vcfg["voice"], vcfg.get("rate", "-2%"), workdir, vcfg.get("tts", "edge"))
    cfgp = make_cfg(story["id"], story, sents, photos, workdir, wav, out_mp4)
    env = dict(os.environ, BUILD_DIR=workdir)
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "build.py"), cfgp], env=env)
    if r.returncode != 0 or not os.path.exists(out_mp4) or probe_duration(out_mp4) < 5:
        raise RuntimeError("video build failed")
    return out_mp4


# ---------------------------------------------------------------- agent run

def load_agent(agent_id):
    d = os.path.join(ROOT, "agents", agent_id)
    cfgp = os.path.join(d, "agent.json")
    if not os.path.exists(cfgp):
        raise SystemExit("unknown agent: " + agent_id)
    with open(cfgp, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["dir"] = d
    return cfg


def load_queue(cfg):
    qdir = os.path.join(cfg["dir"], "queue")
    out = []
    for fn in (sorted(os.listdir(qdir)) if os.path.isdir(qdir) else []):
        if fn.endswith(".json"):
            with open(os.path.join(qdir, fn), encoding="utf-8") as f:
                st = json.load(f)
            st.setdefault("id", os.path.splitext(fn)[0])
            out.append(st)
    return out


def upcoming_slots(cfg, channel, used, now):
    tz = ZoneInfo(cfg.get("timezone", "Europe/Warsaw"))
    times = cfg["slots"].get(channel, [])
    days_ahead = int(cfg.get("days_ahead", 2))
    # keep about days_ahead+1 days of free slots per channel (YouTube has 1 slot/day,
    # so look further ahead if near days are already taken)
    limit = len(times) * (days_ahead + 1)
    res = []
    for day in range(0, days_ahead + 15):
        d = (now.astimezone(tz) + datetime.timedelta(days=day)).date()
        for hm in times:
            hh, mm = [int(x) for x in hm.split(":")]
            dt = datetime.datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz).astimezone(datetime.timezone.utc)
            iso = dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")
            if dt <= now + datetime.timedelta(minutes=15) or iso in used:
                continue
            res.append((dt, iso))
            if len(res) >= limit:
                res.sort()
                return res
    res.sort()
    return res


def with_cta(text, ch):
    """Add a follow / subscribe reminder if the text does not have one."""
    low = text.lower()
    if ch == "youtube":
        if "subscribe" not in low:
            text = text.rstrip() + "\n\nSubscribe for one true story every day."
    else:
        if "follow for" not in low:
            text = text.rstrip() + "\n\nFollow for one true story every day."
    return text


def run_agent(agent_id):
    cfg = load_agent(agent_id)
    state = load_state(agent_id)
    key = os.environ.get("BUFFER_API_KEY", "").strip()
    now = now_utc()
    errors = 0
    queue = load_queue(cfg)
    playbook = hooks.load_playbook(agent_id)
    trends = hooks.trend_words()
    # Free slots per channel, used in order. A slot is only taken when a post is
    # really created, so a story that fails to build does not leave a hole.
    free = {}
    bcfg = cfg.get("buffer", {})
    # YouTube direct upload (YouTube Data API) replaces Buffer for YouTube.
    # It starts only when all 3 secrets are set, so the code can be merged first.
    yt_cfg = cfg.get("youtube", {})
    direct_yt = bool(yt_cfg.get("direct")) and youtube_api.configured()
    channels = [ch for ch in PLATFORMS if bcfg.get(ch)]
    if "youtube" not in channels and cfg.get("slots", {}).get("youtube"):
        if direct_yt:
            channels.append("youtube")
        elif yt_cfg.get("direct"):
            log(state, "youtube direct upload is off: set YT_CLIENT_ID, YT_CLIENT_SECRET and "
                       "YT_REFRESH_TOKEN_%s to turn it on" % agent_id.upper())
    max_scheduled = int(bcfg.get("maxScheduled", 10))  # Buffer free plan: ~10 scheduled posts per channel
    for ch in channels:
        used = set(state["slots"].get(ch, []))
        future = 0
        for iso in used:
            try:
                dt = datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S.000Z").replace(tzinfo=datetime.timezone.utc)
            except ValueError:
                continue
            if dt > now + datetime.timedelta(minutes=15):
                future += 1
        room = max(0, max_scheduled - future)  # leave the rest of the queue for later daily runs
        if ch == "youtube" and direct_yt:
            # YouTube Data API gives 10,000 free units a day per Google project,
            # and one upload costs 1,600. Cap uploads per run so both channels
            # stay inside the daily limit (2 + 2 uploads = 6,400 units).
            room = min(room, int(yt_cfg.get("maxPerRun", 2)))
        free[ch] = [iso for _dt, iso in upcoming_slots(cfg, ch, used, now)][:room]

    any_work = False
    key_error = False
    for st in queue:
        sid = st["id"]
        entry = state["stories"].setdefault(sid, {})
        entry.setdefault("posts", {})
        wanted = [(ch, free[ch][0]) for ch in PLATFORMS
                  if ch in free and ch not in entry["posts"] and free[ch]]
        if not wanted:
            continue
        any_work = True
        if not key:
            if not key_error:
                log(state, "ERROR: secret BUFFER_KEY_%s is not set" % agent_id.upper())
                key_error = True
            errors += 1
            break
        tmp = None
        try:
            buf_wanted = [(ch, iso) for ch, iso in wanted if not (ch == "youtube" and direct_yt)]
            yt_due = next((iso for ch, iso in wanted if ch == "youtube" and direct_yt), None)
            mp4 = None
            if yt_due or (buf_wanted and not entry.get("asset")):
                chosen, table = hooks.pick_hook(st, playbook, trends)
                if chosen and chosen != hooks.normalize(st.get("hook", "")):
                    st = dict(st, hook=chosen)
                    log(state, "hook pick %s: %s (%.1f)" % (sid, chosen, table[0]["score"]))
                tmp = tempfile.mkdtemp(prefix="agent_%s_" % agent_id)
                mp4 = os.path.join(tmp, sid + ".mp4")
                log(state, "build %s" % sid)
                save_state(agent_id, state)
                build_story(st, cfg, os.path.join(tmp, "work"), mp4)
                dur = probe_duration(mp4)
                log(state, "video ok %s %.1fs %d KB" % (sid, dur, os.path.getsize(mp4) // 1024))
            asset = entry.get("asset")
            if buf_wanted and not asset:
                asset = buffer_api.upload_video(key, mp4, cfg["buffer"]["organizationId"])
                entry["asset"] = asset
                entry["built_at"] = now_utc().strftime("%Y-%m-%d %H:%MZ")
                save_state(agent_id, state)
            token = None
            for ch, iso in wanted:
                if ch in entry["posts"]:
                    continue
                if ch == "youtube" and direct_yt:
                    if token is None:
                        token = youtube_api.access_token()
                    vid = youtube_api.upload(token, mp4, st, cfg, iso)
                    entry["posts"][ch] = {"id": vid, "dueAt": iso, "via": "youtube"}
                    used = state["slots"].setdefault(ch, [])
                    if iso not in used:
                        used.append(iso)
                    if free[ch] and free[ch][0] == iso:
                        free[ch].pop(0)
                    log(state, "scheduled %s youtube at %s -> %s" % (sid, iso, vid))
                    save_state(agent_id, state)
                    continue
                text = with_cta(st["caption"] if ch in ("instagram", "tiktok") else st["description"], ch)
                if not text:
                    raise RuntimeError("story %s has no text for %s" % (sid, ch))
                inp = buffer_api.post_input(cfg["buffer"][ch], asset, iso, text, ch, st, cfg.get("youtube", {}))
                res = buffer_api.gql(key, buffer_api.CREATE, {"input": inp})
                out = res.get("data", {}).get("createPost") if isinstance(res.get("data"), dict) else None
                if isinstance(out, dict) and out.get("__typename") == "PostActionSuccess":
                    post = out["post"]
                    entry["posts"][ch] = {"id": post["id"], "dueAt": post["dueAt"]}
                    used = state["slots"].setdefault(ch, [])
                    if iso not in used:
                        used.append(iso)
                    if free[ch] and free[ch][0] == iso:
                        free[ch].pop(0)
                    log(state, "scheduled %s %s at %s -> %s" % (sid, ch, iso, post["id"]))
                    save_state(agent_id, state)
                else:
                    msg = (out or {}).get("message") if isinstance(out, dict) else None
                    if not msg and isinstance(res.get("errors"), list) and res["errors"]:
                        msg = res["errors"][0].get("message")
                    log(state, "ERROR %s %s: %s" % (sid, ch, msg or json.dumps(res)[:300]))
                    save_state(agent_id, state)
                    errors += 1
        except Exception as e:
            log(state, "ERROR %s: %s: %s" % (sid, type(e).__name__, e))
            save_state(agent_id, state)
            errors += 1
        finally:
            if tmp:
                shutil.rmtree(tmp, ignore_errors=True)

    if not any_work:
        log(state, "nothing to schedule (queue empty or all slots full)")
    state["last_run"] = now.strftime("%Y-%m-%d %H:%MZ")
    state["last_errors"] = errors
    log(state, "run done, errors=%d" % errors)
    save_state(agent_id, state)
    return 0 if errors == 0 else 1


def main(argv):
    if len(argv) >= 3 and argv[1] == "--test":
        story_path = argv[2]
        out = None
        if "--out" in argv:
            out = os.path.abspath(argv[argv.index("--out") + 1])
        with open(story_path, encoding="utf-8") as f:
            st = json.load(f)
        st.setdefault("id", os.path.splitext(os.path.basename(story_path))[0])
        tmp = tempfile.mkdtemp(prefix="agent_test_")
        mp4 = out or os.path.join(tmp, st["id"] + ".mp4")
        vcfg = {"voice": os.environ.get("VOICE", "en-US-AndrewNeural"),
                "rate": os.environ.get("RATE", "-2%"),
                "tts": os.environ.get("TTS", "edge")}
        build_story(st, vcfg, os.path.join(tmp, "work"), mp4)
        print("DONE", mp4, round(probe_duration(mp4), 2), "s", flush=True)
        return 0
    if len(argv) != 2:
        print(__doc__)
        return 2
    return run_agent(argv[1])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
