"""Makes dubbed narration for a finished video, one language at a time.

  python dub.py FOLDER hi es        FOLDER is a folder from outbox/ (needs video.mp4 and review.txt)

For each language it writes dub_<code>.wav (the translated narration with the same quiet music, as long as the video; this
is the file to add as an extra audio track in YouTube Studio) and dub_<code>.mp4 (the video with that audio, to listen to).
The captions on screen stay English. The translation is not fact-checked beyond the English script it comes from.
"""
import re, subprocess, sys, wave
from pathlib import Path

import media
from config import COMPOSER, MUSIC, VOICE
from gemini import ask_json, speak

LANGUAGES = {"hi": "Hindi", "es": "Spanish", "pt": "Portuguese (Brazil)", "ar": "Arabic", "id": "Indonesian",
             "fr": "French", "de": "German", "bn": "Bengali", "ta": "Tamil", "te": "Telugu", "ml": "Malayalam"}
LINES = {"type": "OBJECT", "properties": {"lines": {"type": "ARRAY", "items": {"type": "STRING"}}}, "required": ["lines"]}
PROMPT = """Translate this spoken narration for a one-minute history Short into {language}.

- Keep the meaning and every fact exactly; add nothing. Keep proper names as people say them in {language}.
- Natural spoken {language}, as a documentary narrator would say it, in the same calm, curious tone.
- Return exactly {n} lines, one per input line, in the same order. Keep any <short pause> tag where it is.
- Each line no longer than the English line, or only slightly longer, so the narration fits the video.

{script}
"""


def seconds(path):
    out = subprocess.run(f"cd '{COMPOSER}' && npx remotion ffprobe -v error -show_entries format=duration -of csv=p=0 '{path}'",
                         shell=True, capture_output=True, text=True, check=True).stdout
    return float(out.strip().splitlines()[-1])


def script_lines(box):
    review = (box / "review.txt").read_text()
    return [line for line in review.split("\nSCRIPT\n")[1].split("\n\nFACT CHECK")[0].splitlines() if line.strip()]


def dub(box, code):
    box = Path(box).resolve()
    if (box / f"dub_{code}.wav").exists():
        print(f"{code}: already made"); return
    video, length = box / "video.mp4", seconds(box / "video.mp4")
    english = script_lines(box)
    lines = ask_json(PROMPT.format(language=LANGUAGES[code], n=len(english), script="\n".join(english)), LINES)["lines"]
    if len(lines) != len(english):
        raise SystemExit(f"{code}: got {len(lines)} lines for {len(english)}")
    work = box / f"dub_{code}"
    work.mkdir(exist_ok=True)
    (work / "script.txt").write_text("\n".join(lines) + "\n")
    raw = work / "raw.wav"
    speak(" ".join(lines), VOICE, raw)
    voice = work / "voice.wav"
    media.ffmpeg("-i", raw, "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", voice)
    with wave.open(str(voice)) as w:
        spoken = w.getnframes() / w.getframerate()
    room = length - 0.6  # the English video ends its narration this long before the end
    if spoken > room:
        speed = min(spoken / room, 1.25)  # speed up a little rather than cut words
        fast = work / "fast.wav"
        media.ffmpeg("-i", voice, "-filter:a", f"atempo={speed:.3f}", "-c:a", "pcm_s16le", fast)
        fast.replace(voice)
        print(f"{code}: narration {spoken:.1f}s was longer than the video, sped up {speed:.2f}x")
    bed = work / "bed.wav"
    media.music_bed(voice, MUSIC, length, bed)
    out = box / f"dub_{code}.wav"
    media.ffmpeg("-i", voice, "-i", bed, "-filter_complex",
                 "[0:a]volume=1.2,apad[v];[v][1:a]amix=inputs=2:normalize=0:duration=longest[a]",
                 "-map", "[a]", "-t", f"{length:.3f}", "-ar", "48000", "-c:a", "pcm_s16le", out)
    media.ffmpeg("-i", video, "-i", out, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
                 "-shortest", box / f"dub_{code}.mp4")
    print(f"{code}: wrote {out.name} and dub_{code}.mp4 ({length:.0f}s)")


def send(box, code):
    """Sends the audio file to your private review chat as a document, named by video and language."""
    from config import env
    from web import post_form
    token = env("STORY_BOT_TOKEN", "") or env("TELEGRAM_BOT_TOKEN", "")
    chat = env("TELEGRAM_REVIEW_CHAT_ID", "")
    if not (token and chat.isdigit()):
        return
    box = Path(box)
    title = (box / "title.txt").read_text().strip() if (box / "title.txt").exists() else box.name
    post_form(f"https://api.telegram.org/bot{token}/sendDocument",
              {"chat_id": chat, "caption": f"{LANGUAGES[code]} audio for: {title}"},
              {"document": box / f"dub_{code}.wav"})


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--send"]
    for code in args[1:]:
        dub(args[0], code)
        if "--send" in sys.argv:
            send(args[0], code)
