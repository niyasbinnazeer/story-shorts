"""DealCircuit presenter sample: one screenplay, two versions, sent to Telegram for review. Nothing goes to YouTube.

  python dealcircuit_presenter/sample.py frames   presenter face + each shot's first frame (Gemini image), Veo check
  python dealcircuit_presenter/sample.py video    voice, talking shots and Wan shots on Modal, Veo shots, edit, Telegram

Shared by both versions: the face, the first frames, the voice (Gemini TTS) and the talking shots (InfiniteTalk).
Different: the shots of her using the product, made by Wan 2.2 on Modal (free credit) or by Veo 3.1 Lite (paid).
Files land in output/presenter-sample/, which the workflow saves to the branch.
"""
import base64, json, os, subprocess, sys, textwrap, time, urllib.error, urllib.request, wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "output" / "presenter-sample"
BASE = "https://generativelanguage.googleapis.com/v1beta"
IMAGE_MODEL = "gemini-3.1-flash-image"
VEO_MODELS = ["veo-3.1-lite-generate-preview", "veo-3.1-lite-generate-001", "veo-3.1-lite-generate",
              "veo-3.1-fast-generate-preview"]
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
PLAN = json.loads((HERE / "screenplay.json").read_text())


def key():
    return os.environ["GEMINI_API_KEY"]


def call(url, body=None, timeout=300):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers={"x-goog-api-key": key(), "Content-Type": "application/json"})
    for wait in (20, 40, None):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            detail = error.read().decode()[:600]
            if wait is None or error.code not in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {error.code}: {detail}")
            print(f"retrying after HTTP {error.code}: {detail[:200]}", flush=True)
        time.sleep(wait)


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(request, timeout=60).read()


def product_photos():
    """The brand's own black product photos, unaltered: [0] is the main one, used for the frames and the inserts."""
    paths = sorted(OUT.glob("product*.png")) + ([OUT / "product.jpg"] if (OUT / "product.jpg").exists() else [])
    if len(paths) >= 3:
        return [p.read_bytes() for p in paths]
    data = json.loads(fetch(PLAN["product"]["shopify_json"]))["product"]
    images = [i["src"] for i in data["images"]]
    black = [i for i in images if "black" in i.lower()] or images
    print("Brand images:", len(images), "black:", black[:6], flush=True)
    out = []
    for n, url in enumerate(black[:3]):
        raw = fetch(url)
        (OUT / f"product{n}.png").write_bytes(raw)
        out.append(raw)
    return out


def product_photo():
    return product_photos()[0]


def gen_image(prompt, refs, out):
    parts = [{"text": prompt}] + [{"inline_data": {"mime_type": "image/jpeg" if r[:2] == b"\xff\xd8" else "image/png",
                                                     "data": base64.b64encode(r).decode()}} for r in refs]
    reply = call(f"{BASE}/models/{IMAGE_MODEL}:generateContent", {
        "contents": [{"parts": parts}],
        "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "9:16"}}})
    for part in reply["candidates"][0].get("content", {}).get("parts", []):
        blob = part.get("inlineData") or part.get("inline_data")
        if blob:
            out.write_bytes(base64.b64decode(blob["data"]))
            print("image saved", out.name, reply.get("usageMetadata"), flush=True)
            return out.read_bytes()
    raise RuntimeError(f"no image returned: {json.dumps(reply)[:500]}")


REAL = ("Photorealistic vertical frame from a video shot on a modern phone, natural light, real skin texture with pores, "
        "natural imperfect hair, slightly imperfect real home, no beauty filter, no text, no logos added, no watermark.")


def frames():
    """Face and first frames on Modal with open models (the Gemini key has no image allowance)."""
    import modal
    from dealcircuit_presenter.presenter_modal import app, pictures
    OUT.mkdir(parents=True, exist_ok=True)
    product = product_photo()
    face_path = OUT / "face.png"
    face = face_path.read_bytes() if face_path.exists() else b""
    def prompt(s):
        if s.get("base_only"):
            return f"{s['frame']} {REAL}"
        if s.get("base"):
            return ("Picture 1 is a frame from the same video: keep exactly the same woman (face, skin, hair), the same "
                    "clothes, the same room, desk, window light and camera style. Picture 2 is the product: keep its "
                    "exact shape, colour and finish, at true real-life size. "
                    f"New frame: {s['frame']} {REAL}")
        return ("Picture 1 is the presenter: keep exactly her face, skin tone, hair and look. Picture 2 is the product: "
                "keep its exact shape, colour, finish and small logo, at a believable real-life size in her hand or ears. "
                f"New photo: {s['frame']} {REAL}")
    order = sorted((s for s in PLAN["shots"] if s["kind"] != "insert"), key=lambda s: bool(s.get("base")))
    shots = []
    for s in order:
        if (OUT / f"{s['id']}.png").exists():
            continue
        base = OUT / f"{s['base']}.png" if s.get("base") else None
        if base is not None and not base.exists():
            raise SystemExit(f"{s['id']} needs {s['base']}.png first")
        shots.append({"id": s["id"], "prompt": prompt(s), "base_image": base.read_bytes() if base else b"",
                      "base_only": bool(s.get("base_only"))})
    if not shots and face:
        return
    with modal.enable_output(), app.run():
        made = pictures.remote(f"{PLAN['presenter']} She sits at a bright home desk, looking into the camera with a "
                               f"relaxed smile, chest-up framing. {REAL}", face, product, shots)
    for name, data in made.items():
        (OUT / f"{name}.png").write_bytes(data)
        print("saved", name, flush=True)
    print("Veo models this key can use:", veo_models(), flush=True)


def veo_models():
    found = []
    for model in VEO_MODELS:
        try:
            info = call(f"{BASE}/models/{model}", timeout=30)
            found.append((model, info.get("supportedGenerationMethods")))
        except RuntimeError as error:
            print(model, "not available:", str(error)[:120], flush=True)
    return found


# ---------- video ----------

def voice_lines():
    import gemini
    gemini.STYLE = PLAN["voice_style"]
    lines = {}
    for shot in PLAN["shots"]:
        path = OUT / f"{shot['id']}.wav"
        if not path.exists():
            gemini.speak(shot["line"], PLAN["voice"], path)
        with wave.open(str(path)) as w:
            lines[shot["id"]] = (path, w.getnframes() / w.getframerate())
        print(shot["id"], f"voice {lines[shot['id']][1]:.2f} s", flush=True)
    return lines


def veo_shot(shot, picture, model):
    path = OUT / f"{shot['id']}_veo.mp4"
    if path.exists():
        return path
    body = {"instances": [{"prompt": f"{shot['motion']} Photorealistic phone video, natural motion, no text.",
                           "image": {"bytesBase64Encoded": base64.b64encode(picture).decode(),
                                     "mimeType": "image/jpeg" if picture[:2] == b"\xff\xd8" else "image/png"}}],
            "parameters": {"aspectRatio": "9:16", "durationSeconds": 6, "resolution": "720p"}}
    op = call(f"{BASE}/models/{model}:predictLongRunning", body)
    while not op.get("done"):
        time.sleep(15)
        op = call(f"{BASE}/{op['name']}", timeout=60)
    if "error" in op:
        raise RuntimeError(f"Veo error: {op['error']}")
    samples = op["response"]["generateVideoResponse"]["generatedSamples"]
    uri = samples[0]["video"]["uri"]
    request = urllib.request.Request(uri, headers={"x-goog-api-key": key()})
    path.write_bytes(urllib.request.urlopen(request, timeout=300).read())
    print("Veo shot saved", path.name, flush=True)
    return path


def insert_clip(shot, voice_seconds):
    """A close-up from the brand's own photo, unaltered: the photo slowly grows on a soft background, with a fact card."""
    path = OUT / f"{shot['id']}_insert.mp4"
    if path.exists():
        return path
    photo = OUT / f"product{shot['image']}.png"
    length = voice_seconds + 0.6
    card = OUT / f"{shot['id']}_card.txt"
    card.write_text(shot["card"])
    crop = ""
    if shot.get("crop"):
        x, y, w, h = shot["crop"]
        crop = f"crop=iw*{w}:ih*{h}:iw*{x}:ih*{y},"
    ff("-loop", "1", "-i", photo, "-f", "lavfi", "-i", f"color=c=0xEEEAE3:s=720x1280:d={length:.2f}:r=30",
       "-filter_complex",
       f"[0:v]format=rgba,{crop}scale=w='trunc((620+60*t/{length:.2f})/2)*2':h=-2:eval=frame[p];"
       f"[1:v][p]overlay=x=(W-w)/2:y=330-(h-620)/2:shortest=1,"
       f"drawtext=fontfile={FONT}:textfile={card}:fontcolor=0x1E1E1E:fontsize=50:x=(w-text_w)/2:y=170,format=yuv420p[v]",
       "-map", "[v]", "-t", f"{length:.2f}", "-r", "30", "-c:v", "libx264", "-crf", "18", path)
    return path


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def seconds_of(path):
    done = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                          capture_output=True, text=True)
    return float(done.stdout.strip() or 0)


def segment(clip, wav, line, length, out):
    """One shot: video scaled to 720x1280 at 30 fps, our voice line under it, caption burned in (one drawtext per line,
    since a newline in one drawtext shows as a box)."""
    rows = textwrap.wrap(line, 24)
    draws = []
    for n, row in enumerate(rows):
        caption = OUT / f"{out.stem}_{n}.txt"
        caption.write_text(row)
        draws.append(f"drawtext=fontfile={FONT}:textfile={caption}:fontcolor=white:fontsize=46:borderw=5:"
                     f"bordercolor=black:x=(w-text_w)/2:y=h*0.70+{n * 62}")
    ff("-i", clip, "-i", wav, "-filter_complex",
       f"[0:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,fps=30,setsar=1,{','.join(draws)}[v];"
       f"[1:a]aresample=48000,apad[a]",
       "-map", "[v]", "-map", "[a]", "-t", f"{length:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
       "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", out)


def assemble(name, clips, lines):
    parts = []
    for shot in PLAN["shots"]:
        clip = clips.get(shot["id"])
        if not clip:
            raise RuntimeError(f"{name}: no clip for {shot['id']}")
        wav, voice = lines[shot["id"]]
        length = min(max(voice + 0.4, 3.0), seconds_of(clip), shot.get("max_seconds") or 99)
        part = OUT / f"{name}_{shot['id']}.mp4"
        segment(clip, wav, shot["line"], length, part)
        parts.append(part)
    listing = OUT / f"{name}_list.txt"
    listing.write_text("".join(f"file '{p}'\n" for p in parts))
    joined, final = OUT / f"{name}_joined.mp4", OUT / f"{name}.mp4"
    ff("-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", joined)
    total = seconds_of(joined)
    labels = (f"drawtext=fontfile={FONT}:text='AI presenter':fontcolor=white:fontsize=30:box=1:boxcolor=black@0.55:"
              f"boxborderw=10:x=30:y=60,"
              f"drawtext=fontfile={FONT}:text='Affiliate':fontcolor=white:fontsize=30:box=1:boxcolor=black@0.55:"
              f"boxborderw=10:x=w-text_w-30:y=60:enable='lt(t,{total / 3 + 0.5:.2f})'")
    ff("-i", joined, "-vf", labels, "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
       "-c:a", "copy", final)
    print(name, f"{total:.1f} s", final, flush=True)
    return final


def telegram(path, caption):
    from web import post_form
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_REVIEW_CHAT_ID")
    if not (token and chat and chat.isdigit()):
        print("Telegram not configured")
        return
    post_form(f"https://api.telegram.org/bot{token}/sendVideo", {"chat_id": chat, "caption": caption[:1000]},
              {"video": path})
    print("sent to Telegram:", path.name, flush=True)


def video():
    import modal
    from dealcircuit_presenter.presenter_modal import app, animate, talk
    frames()  # any first frame that is missing
    lines = voice_lines()
    pictures = {s["id"]: (OUT / f"{s['id']}.png").read_bytes() for s in PLAN["shots"] if s["kind"] != "insert"}
    for s in PLAN["shots"]:
        if s["kind"] == "insert":
            insert_clip(s, lines[s["id"]][1])
    talks = [{"id": s["id"], "picture": pictures[s["id"]], "voice": lines[s["id"]][0].read_bytes(),
              "seconds": lines[s["id"]][1], "prompt": s["motion"]}
             for s in PLAN["shots"] if s["kind"] == "talk" and not (OUT / f"{s['id']}_talk.mp4").exists()]
    actions = [{"id": s["id"], "picture": pictures[s["id"]], "prompt": s["motion"] + " Photorealistic phone video."}
               for s in PLAN["shots"] if s["kind"] == "action" and not (OUT / f"{s['id']}_wan.mp4").exists()]

    veo = veo_models()
    start = time.time()
    with modal.enable_output(), app.run():
        talk_call = talk.spawn(talks) if talks else None
        wan_call = animate.spawn(actions) if actions else None
        veo_notes = {}
        if veo:  # Veo runs here while Modal works
            for s in PLAN["shots"]:
                if s["kind"] == "action":
                    try:
                        veo_shot(s, pictures[s["id"]], veo[0][0])
                    except Exception as error:
                        veo_notes[s["id"]] = str(error)
                        print("Veo failed for", s["id"], error, flush=True)
        for call_, suffix in ((talk_call, "talk"), (wan_call, "wan")):
            if call_ is None:
                continue
            for sid, data, note in call_.get():
                print(sid, suffix, note[:300], flush=True)
                if data:
                    (OUT / f"{sid}_{suffix}.mp4").write_bytes(data)
    print(f"GPU and Veo work took {time.time() - start:.0f} s", flush=True)

    shared = {s["id"]: OUT / f"{s['id']}_talk.mp4" for s in PLAN["shots"] if s["kind"] == "talk"}
    shared.update({s["id"]: OUT / f"{s['id']}_insert.mp4" for s in PLAN["shots"] if s["kind"] == "insert"})
    shared = {k: v for k, v in shared.items() if v.exists()}
    for name, suffix in (("wan", "wan"),) + ((("veo", "veo"),) if veo else ()):
        clips = dict(shared)
        clips.update({s["id"]: OUT / f"{s['id']}_{suffix}.mp4" for s in PLAN["shots"]
                      if s["kind"] == "action" and (OUT / f"{s['id']}_{suffix}.mp4").exists()})
        try:
            final = assemble(name, clips, lines)
        except Exception as error:
            print(f"{name} version not made: {error}", flush=True)
            continue
        label = "free Wan 2.2 on Modal" if name == "wan" else "Veo 3.1 Lite (paid)"
        telegram(final, f"SAMPLE v4 (same room, trimmed, clean photos), not on YouTube. DealCircuit presenter test: {PLAN['product']['name']}. "
                        f"Shots of her using the product: {label}. Talking shots: InfiniteTalk on Modal.")


if __name__ == "__main__":
    {"frames": frames, "video": video}[sys.argv[1]]()
