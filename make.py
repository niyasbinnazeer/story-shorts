"""Make the next story video.

  python make.py                  the first topic in topics.txt that has not been made
  python make.py "Voynich manuscript"
  python make.py "Voynich manuscript" 1     part 1 of a two-part story (2 for part 2)

The result is a folder in outbox/ to review. Nothing is uploaded.
"""
import json, os, re, shutil, sys, time, wave
from datetime import date

import media, photos, writer
from config import COMPOSER, KEEPER_TALKS, LANGUAGE, MUSIC, ROOT, VOICE, env
from gemini import speak
from listing import write_listing

HISTORY = ROOT / "history.json"
PARTS = ROOT / "parts.json"

def key(title, part=None):
    """The name a video is kept under in history.json."""
    return f"{title} (part {part})" if part else title


def waiting_topics(done, name="topics.txt"):
    path = ROOT / name
    lines = (line.strip() for line in path.read_text().splitlines()) if path.exists() else ()
    return [line for line in lines if line and not line.startswith("#") and line not in done and key(line, 1) not in done]


def made_today(done):
    return any(str(box).startswith(f"outbox/{date.today()}-") for box in done.values())


def main():
    done = json.loads(HISTORY.read_text()) if HISTORY.exists() else {}
    if len(sys.argv) > 1:  # python make.py "Title" [1 or 2]: that topic, or one part of it
        return make(sys.argv[1], done, int(sys.argv[2]) if len(sys.argv) > 2 else None)
    # One video a day: the timer still starts two runs, and the second one stops here. Fewer, better videos give each
    # one a fair test with viewers, and a channel posting twice a day in one template reads as mass-produced.
    if made_today(done):
        print("Today's video is already made; nothing to do.")
        skip()
        return
    topics, india = waiting_topics(done), waiting_topics(done, "topics_india.txt")
    # A part 1 made earlier gets its part 2 first, so the two come out on following days.
    waiting_part_2 = [name[:-len(" (part 1)")] for name in done
                      if name.endswith(" (part 1)") and name[:-len(" (part 1)")] + " (part 2)" not in done]
    # Every other video is an India-linked story: the Iron Pillar of Delhi got far more views than anything else, so
    # this tests whether Indian viewers are the channel's first audience.
    tries = (india[:2] + topics[:2]) if india and len(done) % 2 == 0 else topics[:3]
    # Every third new story is told in two parts, so viewers have a reason to come back the next day and subscribe.
    tries = [(title, 1 if len(done) % 3 == 2 else None) for title in tries]
    tries = [(title, 2) for title in waiting_part_2[:1]] + tries
    if not tries:
        raise SystemExit("Every topic in topics.txt has been made; add more.")
    # If one topic keeps failing, try the next ones so there is still a video today.
    for title, part in tries:
        try:
            return make(title, done, part)
        except (Exception, SystemExit) as error:
            print(f"Could not make {key(title, part)!r}: {error}", flush=True)
    raise SystemExit("The last three topics tried all failed; see the messages above.")


def skip():
    """Tells the workflow that this run made nothing, so it uploads and sends nothing."""
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            out.write("skipped=true\n")


def keeper_speaks(cuts, scenes, voice, keeper, work, public, slug, step):
    """Swaps the keeper's still pictures for clips of him speaking those words. Returns how he appears, for review.
    If Modal fails, the still pictures stay, so the day's video still goes out."""
    names = {f"{slug}/s01.png", f"{slug}/s{len(scenes):02}b.png"}
    mine = [cut for cut in cuts if cut.get("images", [""])[0] in names]
    if not mine:
        return "still picture (no keeper picture in the cuts)"
    step(f"the keeper speaks {len(mine)} parts (Modal GPU)")
    try:
        import keeper_talk
        clips = keeper_talk.clips(voice, keeper, [(c["in_seconds"], c["out_seconds"]) for c in mine], work)
    except Exception as error:
        print("The talking keeper failed, so he stays a still picture:", repr(error), flush=True)
        return f"still picture (talking failed: {error})"[:200]
    swapped = 0
    for k, (cut, clip) in enumerate(zip(mine, clips)):
        length = media.duration(clip)
        if length < cut["out_seconds"] - cut["in_seconds"] - 0.05:  # a short clip would leave an empty end
            print(f"Keeper clip {k} is {length:.2f} s, shorter than its {cut['out_seconds'] - cut['in_seconds']:.2f} s",
                  flush=True)
            continue
        shutil.copy(clip, public / clip.name)
        for unused in ("type", "images", "animation", "particles", "particleColor", "particleCount",
                       "particleIntensity"):
            cut.pop(unused, None)
        cut.update({"source": f"{slug}/{clip.name}", "source_in_seconds": 0,
                    "transition_in": "cut", "transition_out": "cut"})
        swapped += 1
    return "talking" if swapped == len(mine) else f"talking in {swapped} of {len(mine)} parts"


def make(title, done, part=None):
    started = time.time()
    slug = re.sub(r"[^a-z0-9]+", "-", key(title, part).lower()).strip("-")
    work, public = ROOT / "work" / slug, COMPOSER / "public" / slug
    work.mkdir(parents=True, exist_ok=True)
    public.mkdir(parents=True, exist_ok=True)

    def step(message):
        print(f"[{time.time() - started:5.0f}s] {message}", flush=True)

    # Each finished step is kept in work/, so a rerun after a failure carries on from there.
    story_file = work / "story.json"
    if not story_file.exists():
        step(f"writing: {title}")
        # Part 2 is written knowing exactly what part 1 said; part 1's script is kept in parts.json between runs.
        kept = json.loads(PARTS.read_text()) if PARTS.exists() else {}
        previous = kept.get(title, "(not available: tell part 2 so it stands on its own)") if part == 2 else ""
        story, url, problems, minor = writer.write(title, episode=len(done), part=part, previous=previous)
        story_file.write_text(json.dumps({**story, "source": url, "fact_problems": problems, "minor_notes": minor}, indent=2))
    story = json.loads(story_file.read_text())
    scenes = story["scenes"]
    if "photo_credits" not in story:
        step("looking for real photos")
        story["photo_credits"] = photos.assign(title, scenes)
        story_file.write_text(json.dumps(story, indent=2))
    # The hooded Lantern Keeper opens and closes every video when channel/keeper.png exists.
    keeper = ROOT / "channel" / "keeper.png"
    # When he talks, he speaks the whole first sentence to the viewer and the second half of the last one.
    talks = KEEPER_TALKS and keeper.exists() and bool(env("MODAL_TOKEN_ID", ""))
    keeper_note = "talking" if talks else "still picture"
    if keeper.exists():
        if talks:
            scenes[0].pop("detail", None)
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
        # Hindi is written down less uniformly (the same sound can be spelled two ways), so its bar is lower; it
        # still catches a skipped or changed sentence.
        # An accent asked for by hand is heard a little less exactly by the English recogniser, so its bar is lower too.
        if matched >= (0.85 if LANGUAGE != "en" else 0.93 if os.environ.get("STORY_ACCENT") else 0.97):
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

    # The last picture stays up through the closing music, so the video never ends on the renderer's empty background.
    # A hair under the whole frame, because the renderer rounds the video's length up and float maths can tip it over.
    cuts[-1]["out_seconds"] = round(media.on_frame(total + 0.6) - 0.0001, 4)
    if talks:
        keeper_note = keeper_speaks(cuts, scenes, voice, keeper, work, public, slug, step)

    step("music and render")
    media.music_bed(voice, MUSIC, total + 0.6, public / "music.wav")
    box = ROOT / "outbox" / f"{date.today()}-{slug}"
    box.mkdir(parents=True, exist_ok=True)
    # The strangest fact in big letters over the first 2 seconds, for viewers scrolling with the sound off. Not while
    # the keeper speaks (he is the hook then), and not in Hindi, whose letters the title card splits apart.
    overlays = [{"type": "hero_title", "text": story["screen_hook"], "accentColor": "#F5B041", "in_seconds": 0,
                 "out_seconds": round(min(2.4, cuts[0]["out_seconds"]), 3)}] \
        if story.get("screen_hook") and keeper_note != "talking" and LANGUAGE == "en" else []
    media.render({"cuts": cuts, "overlays": overlays, "captions": captions, "tailPaddingSeconds": 0,
                  "audio": {"narration": {"src": f"{slug}/narration.wav", "volume": 1.2},
                            "music": {"src": f"{slug}/music.wav", "volume": 1.0, "loop": False}},
                  "captionStyle": {"wordsPerPage": 5, "fontSize": 54, "bottomOffset": 360},
                  # The renderer's own font has no Hindi letters; Noto Sans Devanagari is installed by the workflow.
                  **({"captionProps": {"fontFamily": "Noto Sans Devanagari, Space Grotesk, sans-serif"}}
                     if LANGUAGE == "hi" else {})},
                 work, box / "video.mp4")

    media.contact_sheet(images, box / "contact.jpg")
    write_listing(box, title, story, story["source"])
    review = [f"Topic: {key(title, part)}", f"Length: {total + 0.6:.0f} s, {writer.words(story)} words, {len(images)} pictures",
              f"Screen text: {story.get('screen_hook') or 'none'}",
              f"Language: {LANGUAGE}", f"Keeper: {keeper_note}", f"Captions matched: {matched:.1%}", "", "SCRIPT"] + [s["text"] for s in scenes]
    review += ["", "FACT CHECK (automatic, not a guarantee)"] + (story["fact_problems"] or ["no problems reported"])
    review += ["", "MINOR NOTES (do not hold the video back)"] + (story.get("minor_notes") or ["none"])
    review += ["", "LISTEN FOR (the speech recogniser heard these differently)"] + (heard_differently or ["nothing"])
    (box / "review.txt").write_text("\n".join(review) + "\n")

    if part == 1:
        kept = json.loads(PARTS.read_text()) if PARTS.exists() else {}
        kept[title] = "\n".join(sc["text"] for sc in scenes)
        PARTS.write_text(json.dumps(kept, indent=2, ensure_ascii=False))
    done[key(title, part)] = str(box.relative_to(ROOT))
    HISTORY.write_text(json.dumps(done, indent=2))
    step(f"ready for review: {box}")


if __name__ == "__main__":
    main()
