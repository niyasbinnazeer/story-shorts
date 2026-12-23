"""Narration checks, images, timed captions, quiet music and the final render."""
import base64, difflib, io, json, re, shutil, subprocess, time, unicodedata, wave

import numpy as np
from PIL import Image
from faster_whisper import WhisperModel

from config import COMPOSER, LANGUAGE, MFLUX, ROOT, env
from web import post_form

RATE = 48000
FPS = 30  # the renderer's frame rate


def on_frame(seconds):
    """Cut times on whole frames, so no frame falls between two pictures and shows the empty background."""
    return round(round(seconds * FPS) / FPS, 4)


CAMERAS = ["zoom-in", "zoom-out", "pan-left", "pan-right", "ken-burns", "drift-up"]  # the same list as writer.py
ART = ("cinematic painterly historical illustration, muted cold blue and warm amber light, "
       "dramatic composition, highly detailed, no text, no letters, no watermark")


def run(args, **kw):
    subprocess.run([str(a) for a in args], check=True, **kw)


def ffmpeg(*args):
    run(["npx", "remotion", "ffmpeg", "-v", "error", "-y", *args], cwd=COMPOSER)


def duration(path):
    """Seconds of a video or sound file, 0 if it cannot be read."""
    done = subprocess.run(["npx", "remotion", "ffprobe", "-v", "error", "-show_entries", "format=duration",
                           "-of", "csv=p=0", str(path)], cwd=COMPOSER, capture_output=True, text=True)
    try:
        return float(done.stdout.strip())
    except ValueError:
        return 0.0


def read(path):
    with wave.open(str(path)) as w:
        data = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float) / 32768
        return data.reshape(-1, w.getnchannels())


def image(prompt, seed, out):
    """Cloudflare Workers AI when its secrets are set, otherwise the model on this Mac."""
    account, token = env("CLOUDFLARE_ACCOUNT_ID", ""), env("CLOUDFLARE_API_TOKEN", "")
    if not (account and token):
        run([MFLUX, "--model", "filipstrand/Z-Image-Turbo-mflux-4bit", "--base-model", "z-image-turbo",
             "--prompt", f"{prompt}, {ART}", "--width", "720", "--height", "1280", "--steps", "9",
             "--seed", seed, "--output", out], capture_output=True)
        return
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/black-forest-labs/flux-2-klein-4b"
    for attempt in range(3):
        try:
            reply = post_form(url, {"prompt": f"{prompt}, {ART}", "width": 720, "height": 1280},
                              headers={"Authorization": f"Bearer {token}"})
            Image.open(io.BytesIO(base64.b64decode(reply["result"]["image"]))).save(out)
            return
        except SystemExit:
            if attempt == 2:
                raise
            time.sleep(20)


def contact_sheet(images, out):
    sheet = Image.new("RGB", (1440, 640 * -(-len(images) // 4)))
    for i, path in enumerate(images):
        sheet.paste(Image.open(path).resize((360, 640)), ((i % 4) * 360, (i // 4) * 640))
    sheet.save(out)


def transcribe(wav):
    mono = read(wav)[:, 0]
    at16k = np.interp(np.arange(0, len(mono), 3), np.arange(len(mono)), mono).astype(np.float32)
    # The English-only model is small and exact; Hindi needs a model that knows many languages, and the larger one
    # hears Hindi far better than the small ones.
    model = "base.en" if LANGUAGE == "en" else "medium"
    segments, _ = WhisperModel(model, device="cpu", compute_type="int8").transcribe(
        at16k, word_timestamps=True, language=LANGUAGE)
    return [(x.word.strip(), x.start, x.end) for s in segments for x in s.words]


DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def norm(word):
    """The letters that count when the script is compared with what was heard. For Hindi, the dot under a letter
    and the moon-dot are left out or made plain, since the recogniser writes them either way for the same sound."""
    word = unicodedata.normalize("NFD", word.lower()).translate(DEVANAGARI_DIGITS).replace("\u093c", "").replace("\u0901", "\u0902")
    return re.sub(r"[^a-z0-9\u0900-\u0963\u0966-\u097f]", "", word)


def differences(script_words, heard):
    """Places where the recogniser heard something else: the reviewer's ears."""
    a = [norm(p) for w in script_words for p in w.split("-") if norm(p)]
    b = [norm(p) for h in heard for p in h[0].split("-") if norm(p)]
    a_joined = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return [f"script '{' '.join(a[i:j])}' heard as '{' '.join(b[k:l])}'"
            for tag, i, j, k, l in a_joined.get_opcodes() if tag != "equal"]


def align(tokens, heard):
    """(start, end) per script word, matched letter by letter, plus the share of letters matched."""
    theirs, clock = "", []
    for word, start, end in heard:
        w = norm(word)
        for k in range(len(w)):
            step = (end - start) / len(w)
            clock.append((start + k * step, start + (k + 1) * step))
        theirs += w
    mine = "".join(norm(t) for t in tokens)
    known = {}
    for a, b, size in difflib.SequenceMatcher(None, mine, theirs, autojunk=False).get_matching_blocks():
        for k in range(size):
            known[a + k] = clock[b + k]
    times, pos = [], 0
    for token in tokens:
        hits = [known[p] for p in range(pos, pos + len(norm(token))) if p in known]
        pos += len(norm(token))
        times.append((hits[0][0], hits[-1][1]) if hits else None)
    for i, t in enumerate(times):
        if t is None:
            before = times[i - 1][1] if i else 0.0
            after = next((x[0] for x in times[i + 1:] if x), before + 0.3)
            times[i] = (before, max(after, before + 0.1))
    return times, len(known) / max(len(mine), 1)


def pages(words):
    """Indexes that end a caption page: phrases split into balanced groups of up to 5 words."""
    ends, begin = set(), 0
    for i, word in enumerate(words):
        if word[-1] in ".?!\u0964" or (word[-1] == "," and i - begin >= 2) or i == len(words) - 1:
            size = i - begin + 1
            groups = -(-size // 5)
            ends |= {begin + round((g + 1) * size / groups) - 1 for g in range(groups)}
            begin = i + 1
    return ends


def joined(words):
    """Puts a mark written on its own, like a Hindi full stop after a space, onto the word before it."""
    out = []
    for word in words:
        if out and not norm(word):
            out[-1] += word
        else:
            out.append(word)
    return out


def captions_and_cuts(scenes, heard, total, slug):
    texts = [joined(re.sub(r"<[^>]*>\s*", "", s["text"]).split()) for s in scenes]
    times, matched = align([w for t in texts for w in t], heard)
    captions, spans, scene_times, at = [], [], [], 0
    for words in texts:
        mine = times[at:at + len(words)]
        ends = pages(words)
        captions += [{"word": w, "startMs": round(a * 1000), "endMs": round(b * 1000), "pageBreakAfter": i in ends}
                     for i, (w, (a, b)) in enumerate(zip(words, mine))]
        spans.append((mine[0][0], mine[-1][1]))
        scene_times.append(mine)
        at += len(words)
    edges = [0.0] + [(a[1] + b[0]) / 2 for a, b in zip(spans, spans[1:])] + [total]
    cuts = []
    for i, (s, mine) in enumerate(zip(scenes, scene_times), 1):
        start, end = edges[i - 1], edges[i]
        shots = [(f"s{i:02}.png", s["camera"], start)]
        # A scene with a detail picture switches to it on the word nearest its middle, so the picture changes about
        # every 2 seconds instead of every 4 to 7.
        if s.get("detail") and len(mine) > 1:
            middle = (start + end) / 2
            j = min(range(1, len(mine)), key=lambda k: abs(mine[k][0] - middle))
            camera = s.get("detail_camera") or (CAMERAS[(CAMERAS.index(s["camera"]) + 3) % len(CAMERAS)]
                                                if s["camera"] in CAMERAS else s["camera"])
            shots.append((f"s{i:02}b.png", camera, (mine[j - 1][1] + mine[j][0]) / 2))
        for k, (name, camera, at_) in enumerate(shots):
            until = shots[k + 1][2] if k + 1 < len(shots) else end
            cuts.append({"id": f"s{i}{'ab'[k]}", "source": "", "type": "anime_scene", "images": [f"{slug}/{name}"],
                         "animation": camera, "particles": s["particles"], "particleColor": "#FFFFFF",
                         "particleCount": 25, "particleIntensity": 0.5,
                         "in_seconds": on_frame(at_), "out_seconds": on_frame(until)})
    return captions, cuts, matched, differences([w for t in texts for w in t], heard)


def music_bed(narration_wav, track, total, out_wav):
    """A very quiet bed: about -30 dB in pauses, 8 dB lower while the narrator speaks."""
    decoded = out_wav.with_suffix(".decoded.wav")
    ffmpeg("-i", ROOT / f"music_tracks/{track}.mp3", "-ar", RATE, "-ac", "2", "-c:a", "pcm_s16le", decoded)
    music = read(decoded)
    decoded.unlink()
    music = music[np.argmax(np.abs(music).max(axis=1) > 0.01):]
    n = int(total * RATE)
    music = np.tile(music, (n // len(music) + 1, 1))[:n]
    music *= 10 ** ((-30 - 20 * np.log10(np.sqrt(np.mean(music ** 2)) + 1e-9)) / 20)
    voice = read(narration_wav)[:, 0]
    voice = np.pad(voice, (0, max(n - len(voice), 0)))[:n]
    window = np.ones(int(0.4 * RATE)) / int(0.4 * RATE)

    def smooth(x):
        size = 1 << (len(x) + len(window)).bit_length()
        full = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(window, size), size)
        return full[len(window) // 2:len(window) // 2 + len(x)]

    speaking = np.clip(smooth(np.clip(np.sqrt(smooth(voice ** 2).clip(0)) / 0.05, 0, 1)), 0, 1)
    music *= (1 - 0.6 * speaking)[:, None]
    up, down = int(1.0 * RATE), int(2.5 * RATE)
    music[:up] *= np.linspace(0, 1, up)[:, None]
    music[-down:] *= np.linspace(1, 0, down)[:, None]
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes((music.clip(-1, 1) * 32767).astype(np.int16).tobytes())


def render(props, work, out):
    props_file, raw = work / "props.json", work / "raw.mp4"
    props_file.write_text(json.dumps(props, indent=2))
    run(["npx", "remotion", "render", "src/index.tsx", "Explainer", raw, f"--props={props_file}",
         "--width=1080", "--height=1920"], cwd=COMPOSER, capture_output=True)
    ffmpeg("-i", raw, "-c:v", "libx264", "-crf", "26", "-preset", "slow", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out)
    raw.unlink()
