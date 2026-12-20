"""Make the next story video.

  python make.py                  the first topic in topics.txt that has not been made
  python make.py "Voynich manuscript"

The result is a folder in outbox/ to review. Nothing is uploaded.
"""
import json, re, shutil, sys, time, wave
from datetime import date

import media, photos, writer
from config import COMPOSER, MUSIC, ROOT, VOICE
from gemini import speak
from listing import write_listing

HISTORY = ROOT / "history.json"

def waiting_topics(done, name="topics.txt"):
    path = ROOT / name
    lines = (line.strip() for line in path.read_text().splitlines()) if path.exists() else ()
    return [line for line in lines if line and not line.startswith("#") and line not in done]


def main():
    done = json.loads(HISTORY.read_text()) if HISTORY.exists() else {}
    if len(sys.argv) > 1:
        return make(sys.argv[1], done)
    topics, india = waiting_topics(done), waiting_topics(done, "topics_india.txt")
    # Every other video is an India-linked story (about one a day): the Iron Pillar of Delhi got far more views than
    # anything else, so this tests whether Indian viewers are the channel's first audience.
    tries = (india[:2] + topics[:2]) if india and len(done) % 2 == 0 else topics[:3]
    if not tries:
        raise SystemExit("Every topic in topics.txt has been made; add more.")
    # If one topic keeps failing, try the next ones so there is still a video today.
    for title in tries:
        try:
            return make(title, done)
        except (Exception, SystemExit) as error:
            print(f"Could not make {title!r}: {error}", flush=True)
    raise SystemExit("The last three topics tried all failed; see the messages above.")


def make(title, done):
    started = time.time()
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
        story, url, problems, minor = writer.write(title, episode=len(done))
        story_file.write_text(json.dumps({**story, "source": url, "fact_problems": problems, "minor_notes": minor}, indent=2))
    story = json.loads(story_file.read_text())
    scenes = story["scenes"]
    if "photo_credits" not in story:
        step("looking for real photos")
        story["photo_credits"] = photos.assign(title, scenes)
        story_file.write_text(json.dumps(story, indent=2))
    # The hooded Lantern Keeper opens and closes every video when channel/keeper.png exists.
    keeper = ROOT / "channel" / "keeper.png"
    if keeper.exists():
        scenes[0]["camera"] = "zoom-in"
        scenes[-1]["detail"] = scenes[-1].get("detail") or "keeper"
        scenes[-1]["detail_camera"] = "zoom-out"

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
        shots = [(work / f"s{i:02}.png", scene["prompt"], 300 + i)]
        if scene.get("detail"):  # a second, closer picture halfway through the sentence
            shots.append((work / f"s{i:02}b.png", scene["detail"], 400 + i))
        for out, prompt, seed in shots:
            if not out.exists():
                step(f"image {out.stem} of scene {i} of {len(scenes)}")
                if keeper.exists() and (out.name == "s01.png" or (i == len(scenes) and out.stem.endswith("b"))):
                    photos.cover(keeper, out)
                elif scene.get("photo") and not out.stem.endswith("b"):
                    try:
                        photos.frame(scene["photo"]["url"], out)
                    except Exception as error:  # a photo that will not download gets a painted picture instead
                        print("Photo failed, painting instead:", error)
                        media.image(prompt, seed, out)
                else:
                    media.image(prompt, seed, out)
            shutil.copy(out, public / out.name)
            images.append(out)

    step("music and render")
    media.music_bed(voice, MUSIC, total + 0.6, public / "music.wav")
    box = ROOT / "outbox" / f"{date.today()}-{slug}"
    box.mkdir(parents=True, exist_ok=True)
    # The strangest fact in big letters over the first 2 seconds, for viewers scrolling with the sound off.
    overlays = [{"type": "hero_title", "text": story["screen_hook"], "accentColor": "#F5B041", "in_seconds": 0,
                 "out_seconds": round(min(2.4, cuts[0]["out_seconds"]), 3)}] if story.get("screen_hook") else []
    # The last picture stays up through the closing music, so the video never ends on the renderer's empty background.
    # A hair under the whole frame, because the renderer rounds the video's length up and float maths can tip it over.
    cuts[-1]["out_seconds"] = round(media.on_frame(total + 0.6) - 0.0001, 4)
    media.render({"cuts": cuts, "overlays": overlays, "captions": captions, "tailPaddingSeconds": 0,
                  "audio": {"narration": {"src": f"{slug}/narration.wav", "volume": 1.2},
                            "music": {"src": f"{slug}/music.wav", "volume": 1.0, "loop": False}},
                  "captionStyle": {"wordsPerPage": 5, "fontSize": 54, "bottomOffset": 360}},
                 work, box / "video.mp4")

    media.contact_sheet(images, box / "contact.jpg")
    write_listing(box, title, story, story["source"])
    review = [f"Topic: {title}", f"Length: {total + 0.6:.0f} s, {writer.words(story)} words, {len(images)} pictures",
              f"Screen text: {story.get('screen_hook') or 'none'}",
              f"Captions matched: {matched:.1%}", "", "SCRIPT"] + [s["text"] for s in scenes]
    review += ["", "FACT CHECK (automatic, not a guarantee)"] + (story["fact_problems"] or ["no problems reported"])
    review += ["", "MINOR NOTES (do not hold the video back)"] + (story.get("minor_notes") or ["none"])
    review += ["", "LISTEN FOR (the speech recogniser heard these differently)"] + (heard_differently or ["nothing"])
    (box / "review.txt").write_text("\n".join(review) + "\n")

    done[title] = str(box.relative_to(ROOT))
    HISTORY.write_text(json.dumps(done, indent=2))
    step(f"ready for review: {box}")


if __name__ == "__main__":
    main()
