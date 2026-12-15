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
    return translate(clean("title.txt"), clean("description.txt"))


def translate(title, description):
    out = ask_json(PROMPT.format(title=title, description=description), SCHEMA)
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


def everything():
    """Adds translations to every video on the channel that has none, using its own title and description."""
    import youtube
    auth = youtube.saved_sign_in()
    access = youtube.token({**auth, "grant_type": "refresh_token"})["access_token"]
    youtube.check_channel(access)
    head = {"Authorization": f"Bearer {access}"}
    uploads = youtube.send(f"{youtube.API}/channels?part=contentDetails&mine=true", headers=head)[1]
    playlist = uploads["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    items = youtube.send(f"{youtube.API}/playlistItems?part=contentDetails&maxResults=50&playlistId={playlist}", headers=head)[1]["items"]
    ids = ",".join(i["contentDetails"]["videoId"] for i in items)
    videos = youtube.send(f"{youtube.API}/videos?part=snippet,localizations&id={ids}", headers=head)[1]["items"]
    for v in videos:
        if v.get("localizations", {}).keys() - {"en"}:
            print(v["id"], "already has translations:", v["snippet"]["title"]); continue
        found = translate(v["snippet"]["title"], v["snippet"]["description"])
        body = {"id": v["id"], "localizations": {**found, "en": {"title": v["snippet"]["title"], "description": v["snippet"]["description"]}}}
        youtube.send(f"{youtube.API}/videos?part=localizations", json.dumps(body).encode(),
                     {**head, "Content-Type": "application/json"}, method="PUT")
        print(v["id"], "translated:", v["snippet"]["title"])


if __name__ == "__main__":
    everything() if sys.argv[1:] == ["--all"] else apply(sys.argv[1])
