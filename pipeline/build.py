#!/usr/bin/env python3
"""Build vertical short videos (1080x1920) from stills + voice + music with ffmpeg.
v2 style: Ken Burns photos, hook, captions, brand tag, red chip, progress bar, end card."""
import json, os, subprocess, sys

W, H, FPS = 1080, 1920, 30
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.environ.get("BUILD_DIR") or os.path.join(ROOT, "build")
FONTS = os.path.join(ROOT, "fonts")

YELLOW = "&H0000D4FF"   # #FFD400
RED = "&H003539E5"      # #E53935
WHITE = "&H00FFFFFF"
BLACK = "&H00000000"


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("CMD FAILED:", " ".join(cmd)[:400])
        print(r.stderr[-1800:])
        raise SystemExit(1)
    return r


def probe_ar(path):
    r = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height", "-of", "csv=p=0", path])
    w, h = r.stdout.strip().split(",")[:2]
    return int(w) / int(h)


def ass_time(t):
    t = max(0.0, t)
    h = int(t // 3600); m = int((t % 3600) // 60); s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def chunk_sentence(text, t0, t1, max_words=3, max_chars=17):
    words = text.split()
    chunks, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or len(" ".join(cur + [w])) > max_chars):
            chunks.append(cur); cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    total = sum(len(" ".join(c)) for c in chunks)
    cues, acc = [], 0.0
    for c in chunks:
        frac = len(" ".join(c)) / total if total else 1 / len(chunks)
        a = t0 + (t1 - t0) * acc
        acc += frac
        b = t0 + (t1 - t0) * acc
        cues.append((a, b, " ".join(c).upper()))
    return cues


def esc(s):
    return s.replace("\\", "").replace("{", "(").replace("}", ")")


def write_ass(path, cfg, cues):
    D = cfg["duration"]
    vend = cfg["voice_end"]
    chip = cfg.get("chip", "")
    hook = cfg.get("hook")
    end = cfg["endcard"]
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,Anton,92,{WHITE},{WHITE},{BLACK},&H80000000,-1,0,0,0,100,100,1,0,1,8,3,2,55,55,430,1
Style: Hook,Anton,112,{YELLOW},{WHITE},{BLACK},&H80000000,-1,0,0,0,100,100,1,0,1,9,4,8,50,50,250,1
Style: Brand,Anton,42,{WHITE},{WHITE},{BLACK},&H80000000,-1,0,0,0,100,100,3,0,1,4,0,7,44,44,44,1
Style: Tag,Anton,30,{WHITE},{WHITE},{RED},{RED},-1,0,0,0,100,100,2,0,3,14,0,9,44,44,40,1
Style: Chip,Anton,32,{WHITE},{WHITE},{RED},{RED},-1,0,0,0,100,100,1,0,3,12,0,7,44,44,110,1
Style: Bar,Anton,20,{YELLOW},{YELLOW},{YELLOW},{BLACK},-1,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
Style: E1,Anton,118,{YELLOW},{YELLOW},{BLACK},&H80000000,-1,0,0,0,100,100,2,0,1,7,0,5,40,40,0,1
Style: E2,Anton,70,{WHITE},{WHITE},{BLACK},&H80000000,-1,0,0,0,100,100,4,0,1,5,0,5,40,40,0,1
Style: E3,Anton,34,{WHITE},{WHITE},{BLACK},&H80000000,-1,0,0,0,100,100,3,0,1,3,0,5,40,40,0,1
Style: Pill,Anton,44,{WHITE},{WHITE},{RED},{RED},-1,0,0,0,100,100,2,0,3,22,0,5,40,40,0,1
Style: E4,Anton,27,&H00DDDDDD,&H00DDDDDD,{BLACK},&H80000000,-1,0,0,0,100,100,1,0,1,3,0,5,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    L = [head]
    t_all0, t_all1 = ass_time(0.0), ass_time(D)

    # progress bar (grows left to right)
    L.append(f"Dialogue: 6,{t_all0},{t_all1},Bar,,0,0,0,,{{\\an7\\pos(0,0)\\fscx0\\t(0,{int(D*1000)},\\fscx100)\\p1}}m 0 0 l 1080 0 1080 12 0 12{{\\p0}}\n")
    # persistent brand + tags
    L.append(f"Dialogue: 5,{t_all0},{t_all1},Brand,,0,0,0,,{{\\fad(150,0)}}BEYOND REASON\n")
    L.append(f"Dialogue: 5,{t_all0},{t_all1},Tag,,0,0,0,,{{\\fad(150,0)}}REAL PHOTO\n")
    if chip:
        L.append(f"Dialogue: 5,{t_all0},{t_all1},Chip,,0,0,0,,{{\\fad(150,0)}}{esc(chip)}\n")
    # hook
    if hook:
        a, b, txt = hook
        L.append(f"Dialogue: 7,{ass_time(a)},{ass_time(b)},Hook,,0,0,0,,{{\\fad(120,250)}}{esc(txt).replace('|', chr(92) + 'N')}\n")
    # captions
    for a, b, txt in cues:
        L.append(f"Dialogue: 4,{ass_time(a)},{ass_time(b)},Sub,,0,0,0,,{{\\fad(60,40)}}{esc(txt)}\n")
    # follow / subscribe reminder (middle of the video)
    cta_a = min(max(D * 0.45, 6.0), max(vend - 2.8, 0.5))
    cta_b = min(cta_a + 2.6, D)
    if cta_b - cta_a > 1.0:
        L.append(f"Dialogue: 7,{ass_time(cta_a)},{ass_time(cta_b)},Pill,,0,0,0,,{{\\pos(540,440)\\fad(150,150)}}FOLLOW & SUBSCRIBE\n")
    # end card (tail)
    if end:
        s = ass_time(vend + 0.10)
        fad = "{\\fad(220,0)}"
        L.append(f"Dialogue: 8,{s},{t_all1},E1,,0,0,0,,{{\\pos(540,700)\\fad(220,0)}}{esc(end[0])}\n")
        L.append(f"Dialogue: 8,{s},{t_all1},E2,,0,0,0,,{{\\pos(540,880)\\fad(220,0)}}BEYOND REASON\n")
        L.append(f"Dialogue: 8,{s},{t_all1},E3,,0,0,0,,{{\\pos(540,975)\\fad(220,0)}}ONE TRUE STORY EVERY DAY\n")
        L.append(f"Dialogue: 8,{s},{t_all1},Pill,,0,0,0,,{{\\pos(540,1165)\\fad(220,0)}}FOLLOW & SUBSCRIBE\n")
        L.append(f"Dialogue: 8,{s},{t_all1},E4,,0,0,0,,{{\\pos(540,1340)\\fad(220,0)}}{esc(end[1])}\n")
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(L))


def make_segment(img, dur, out, idx):
    ar = probe_ar(img)
    frames = max(1, int(round(dur * FPS)))
    rate = 0.11 / frames
    base = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.3f}", "-i", img]
    enc = ["-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
           "-r", str(FPS), "-frames:v", str(frames), out]
    if idx % 2 == 0:
        z = f"min(1+{rate:.6f}*on,1.13)"
    else:
        z = f"max(1.13-{rate:.6f}*on,1.0)"
    center = "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
    if ar < 0.85:  # portrait: fill the frame
        vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
              f"zoompan=z='{z}':{center}:d=1:s={W}x{H}:fps={FPS},format=yuv420p")
        run(base + ["-vf", vf] + enc)
    else:  # landscape/square: blurred background + sharp picture in the middle
        fc = (
            f"[0:v]split=2[bg][fg];"
            f"[bg]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
            f"boxblur=30:4,eq=brightness=-0.18:saturation=0.8,"
            f"zoompan=z='min(1+{rate:.6f}*on,1.08)':{center}:d=1:s={W}x{H}:fps={FPS}[bgz];"
            f"[fg]scale={W}:-2[fg2];"
            f"[bgz][fg2]overlay=(W-w)/2:(H-h)/2,format=yuv420p[v]"
        )
        run(base + ["-filter_complex", fc, "-map", "[v]"] + enc)


def make_tail(dur, out):
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x0c0c12:s={W}x{H}:r={FPS}",
         "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
         "-pix_fmt", "yuv420p", "-r", str(FPS), out])


def build(cfg):
    name = cfg["name"]
    segdir = os.path.join(WORK, "seg_" + name)
    os.makedirs(segdir, exist_ok=True)
    segs = []
    for i, (img, t0, t1) in enumerate(cfg["scenes"]):
        dur = t1 - t0
        out = os.path.join(segdir, f"s{i:02d}.mp4")
        if not (os.path.exists(out) and not cfg.get("force", False)):
            make_segment(img, dur, out, i)
        segs.append(out)
        print(f"  seg {i:02d} {os.path.basename(img)} {t0:.2f}-{t1:.2f}", flush=True)
    tail = cfg["duration"] - cfg["voice_end"]
    if tail > 0.2:
        out = os.path.join(segdir, "tail.mp4")
        if not os.path.exists(out):
            make_tail(tail, out)
        segs.append(out)
    lst = os.path.join(segdir, "list.txt")
    with open(lst, "w") as f:
        for s in segs:
            f.write(f"file '{s}'\n")
    silent = os.path.join(segdir, "silent.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", silent])

    cues = []
    for (t0, t1, text) in cfg["sentences"]:
        cues += chunk_sentence(text, t0, t1)
    ass = os.path.join(segdir, "subs.ass")
    write_ass(ass, cfg, cues)
    D = cfg["duration"]
    out = os.path.join(ROOT, cfg["out"])
    fc = (
        f"[0:v]ass='{ass}':fontsdir='{FONTS}'[v];"
        f"[1:a]atrim=0:{D:.2f},volume={cfg.get('music_vol', 0.15):.3f},"
        f"afade=t=in:st=0:d=1.5,afade=t=out:st={D-2.5:.2f}:d=2.5[m];"
        f"[2:a]aresample=48000,apad[voz];"
        f"[voz][m]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95,aresample=48000[a]"
    )
    run(["ffmpeg", "-y", "-v", "error", "-i", silent, "-stream_loop", "-1", "-i", cfg["music"],
         "-i", cfg["voice"], "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{D:.2f}", out])
    print("DONE", out, round(D, 2), "s", flush=True)


def load_cfg(path):
    with open(path) as f:
        cfg = json.load(f)
    cfg["scenes"] = [(os.path.join(ROOT, img), a, b) for img, a, b in cfg["scenes"]]
    cfg["voice"] = os.path.join(ROOT, cfg["voice"])
    cfg["music"] = os.path.join(ROOT, cfg["music"])
    return cfg


if __name__ == "__main__":
    build(load_cfg(sys.argv[1]))
