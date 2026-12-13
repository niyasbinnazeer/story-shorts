"""Make the next story video.

  python make.py                  the first topic in topics.txt that has not been made
  python make.py "Voynich manuscript"

The result is a folder in outbox/ to review. Nothing is uploaded.
"""
import json, re, shutil, sys, time, wave
from datetime import date

import media, writer
from config import COMPOSER, MUSIC, ROOT, VOICE
from gemini import speak

HISTORY = ROOT / "history.json"
CREDIT = ('Music: "{}" by Kevin MacLeod (incompetech.com)\nLicensed under Creative Commons: By Attribution 4.0\n'
          "https://creativecommons.org/licenses/by/4.0/")


def next_topic(done):
    for line in (ROOT / "topics.txt").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and line not in done:
            return line
    raise SystemExit("Every topic in topics.txt has been made; add more.")


def main():
    started = time.time()
    done = json.loads(HISTORY.read_text()) if HISTORY.exists() else {}
    title = sys.argv[1] if len(sys.argv) > 1 else next_topic(done)
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    work, public = ROOT / "work" / slug, COMPOSER / "public" / slug
    work.mkdir(parents=True, exist_ok=True)
    public.mkdir(parents=True, exist_ok=True)

    def step(message):
        print(f"[{time.time() - started:5.0f}s] {message}", flush=True)

    # Each finished step is kept in work/, so a rerun after a failure carries on from there.
    story_file = work / "story.json"
    if not story_file.exists():
        step(f"writing: {title}")
        story, url, problems = writer.write(title)
        story_file.write_text(json.dumps({**story, "source": url, "fact_problems": problems}, indent=2))
    story = json.loads(story_file.read_text())
    scenes = story["scenes"]

    raw_voice = work / "narration_raw.wav"
    voice = public / "narration.wav"
    # The voice model sometimes skips or changes words, so check each take and record again if needed.
    for take in range(1, 4):
        if not raw_voice.exists():
            step(f"narrating, take {take}")
            speak(" ".join(s["text"] for s in scenes), VOICE, raw_voice)
        media.ffmpeg("-i", raw_voice, "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", voice)
        with wave.open(str(voice)) as w:
            total = w.getnframes() / w.getframerate()
        step("timing captions")
        captions, cuts, matched, heard_differently = media.captions_and_cuts(
            scenes, media.transcribe(voice), total, slug)
        if matched >= 0.97:
            break
        step(f"only {matched:.0%} of the script matched: " + "; ".join(heard_differently))
        raw_voice.replace(work / f"narration_rejected_{take}.wav")
    else:
        raise SystemExit("Three narration takes did not match the script closely enough.")

    images = []
    for i, scene in enumerate(scenes, 1):
        out = work / f"s{i:02}.png"
        if not out.exists():
            step(f"image {i} of {len(scenes)}")
            media.image(scene["prompt"], 300 + i, out)
        shutil.copy(out, public / out.name)
        images.append(out)

    step("music and render")
    media.music_bed(voice, MUSIC, total + 0.6, public / "music.wav")
    box = ROOT / "outbox" / f"{date.today()}-{slug}"
    box.mkdir(parents=True, exist_ok=True)
    media.render({"cuts": cuts, "captions": captions, "tailPaddingSeconds": 0.6,
                  "audio": {"narration": {"src": f"{slug}/narration.wav", "volume": 1.2},
                            "music": {"src": f"{slug}/music.wav", "volume": 1.0, "loop": False}},
                  "captionStyle": {"wordsPerPage": 5, "fontSize": 54, "bottomOffset": 360}},
                 work, box / "video.mp4")

    media.contact_sheet(images, box / "contact.jpg")
    (box / "title.txt").write_text(story["title"] + "\n")
    (box / "description.txt").write_text("\n\n".join([
        story["hook"], f"Source: {story['source']}", CREDIT.format(MUSIC),
        "The narration and pictures are AI-generated; the scenes are imagined, not historical records.",
        " ".join(story["hashtags"] + ["#shorts"])]) + "\n")
    review = [f"Topic: {title}", f"Length: {total + 0.6:.0f} s, {writer.words(story)} words",
              f"Captions matched: {matched:.1%}", "", "SCRIPT"] + [s["text"] for s in scenes]
    review += ["", "FACT CHECK (automatic, not a guarantee)"] + (story["fact_problems"] or ["no problems reported"])
    review += ["", "LISTEN FOR (the speech recogniser heard these differently)"] + (heard_differently or ["nothing"])
    (box / "review.txt").write_text("\n".join(review) + "\n")

    done[title] = str(box.relative_to(ROOT))
    HISTORY.write_text(json.dumps(done, indent=2))
    step(f"ready for review: {box}")


if __name__ == "__main__":
    main()
