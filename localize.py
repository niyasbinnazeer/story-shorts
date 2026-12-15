"""Translated titles and descriptions, so viewers browsing YouTube in another language see their own.

  python localize.py FOLDER      applies them to the video already uploaded from that folder (needs youtube.txt)
"""
import json, sys
from pathlib import Path

from gemini import ask_json

LANGUAGES = {"hi": "Hindi", "ta": "Tamil", "ml": "Malayalam", "es": "Spanish"}
ITEM = {"type": "OBJECT", "properties": {"title": {"type": "STRING"}, "description": {"type": "STRING"}},
        "required": ["title", "description"]}
SCHEMA = {"type": "OBJECT", "properties": {code: ITEM for code in LANGUAGES}, "required": list(LANGUAGES)}
PROMPT = """Translate this YouTube video title and description into Hindi (hi), Tamil (ta), Malayalam (ml) and Spanish (es).

- Natural, as a native speaker would write it. Keep every fact exactly; add nothing.
- Keep URLs, hashtags (the # words stay as they are, in English), the music credit and the line breaks unchanged.
- The title must be 100 characters or fewer.

TITLE: {title}

DESCRIPTION:
{description}
"""


def translations(box):
    box = Path(box)
    clean = lambda name: (box / name).read_text().replace("<", "").replace(">", "").strip()
    out = ask_json(PROMPT.format(title=clean("title.txt"), description=clean("description.txt")), SCHEMA)
    return {code: {"title": t["title"][:100], "description": t["description"][:4900]} for code, t in out.items()}


def apply(box):
    """Adds the translations to a video that is already on the channel."""
    import youtube
    box = Path(box).resolve()
    video = (box / "youtube.txt").read_text().split()[0]
    auth = youtube.saved_sign_in()
    access = youtube.token({**auth, "grant_type": "refresh_token"})["access_token"]
    youtube.check_channel(access)
    body = {"id": video, "localizations": translations(box)}
    _, done = youtube.send(f"{youtube.API}/videos?part=localizations", json.dumps(body).encode(),
                           {"Authorization": f"Bearer {access}", "Content-Type": "application/json"}, method="PUT")
    print(video, "now has translations for:", ", ".join(done.get("localizations", {})))


if __name__ == "__main__":
    apply(sys.argv[1])
