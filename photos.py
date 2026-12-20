"""Real photos for a story: freely licensed pictures from the Wikipedia article, framed for a vertical video."""
import html, json, re, time, urllib.parse, urllib.request

from PIL import Image, ImageEnhance, ImageFilter

from gemini import ask_json

W, H = 720, 1280
SKIP = re.compile(r"logo|icon|map|flag|symbol|coat.of.arms|locator|signature|diagram|chart|commons-|edit-|question", re.I)
FREE = re.compile(r"public domain|^pd|cc0|cc by", re.I)


def _get(params):
    url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({**params, "format": "json"})
    request = urllib.request.Request(url, headers={"User-Agent": "story-shorts/1.0"})
    for wait in (10, 30, None):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)


def _plain(text, limit=200):
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()[:limit]


def candidates(title, limit=12):
    """Freely licensed photos in the article: {name, url, about, credit}. Drawings, maps and logos are left out."""
    data = _get({"action": "query", "generator": "images", "titles": title, "redirects": 1, "gimlimit": 50,
                 "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1280})
    found = []
    for page in (data.get("query", {}).get("pages", {}) or {}).values():
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {})
        licence = _plain(meta.get("LicenseShortName", {}).get("value"), 60)
        if (info.get("mime") not in ("image/jpeg", "image/png") or info.get("width", 0) < 700
                or SKIP.search(page["title"]) or not FREE.search(licence)):
            continue
        artist = _plain(meta.get("Artist", {}).get("value"), 80) or "Unknown"
        found.append({"name": page["title"], "url": info.get("thumburl") or info["url"],
                      "about": _plain(meta.get("ImageDescription", {}).get("value")) or page["title"],
                      "credit": f"{page['title'].removeprefix('File:')} by {artist} ({licence}), Wikimedia Commons"})
    return found[:limit]


PROMPT = """Here are the 8 lines of a short video and some real photos. For each line, pick the photo that shows exactly
what that line talks about as it looks in real life (a place or object that still exists), or 0 when no photo fits or the
line is about the past. Use each photo at most once and at most 5 photos in all. Lines 1 and 8 always get 0.

LINES:
{lines}

PHOTOS:
{photos}
"""
CHOICES = {"type": "OBJECT", "properties": {"choices": {"type": "ARRAY", "items": {"type": "INTEGER"}}},
           "required": ["choices"]}


def assign(title, scenes):
    """Sets scene["photo"] = {url, credit} on the lines a real photo fits. Returns the credits used."""
    try:
        found = candidates(title)
    except Exception as error:  # photos are a bonus: the video goes ahead with painted pictures only
        print("No real photos this time:", error)
        return []
    if not found:
        return []
    lines = "\n".join(f"{i}. {re.sub(r'<[^>]*>', '', s['text'])}" for i, s in enumerate(scenes, 1))
    photos = "\n".join(f"{i}. {p['about']}" for i, p in enumerate(found, 1))
    choices = ask_json(PROMPT.format(lines=lines, photos=photos), CHOICES)["choices"]
    used, credits = set(), []
    for i, (scene, pick) in enumerate(zip(scenes, choices), 1):
        if 1 < i < len(scenes) and 1 <= pick <= len(found) and pick not in used and len(used) < 5:
            used.add(pick)
            scene["photo"] = {"url": found[pick - 1]["url"], "credit": found[pick - 1]["credit"]}
            credits.append(found[pick - 1]["credit"])
    return credits


def cover(source, out):
    """Fills the vertical frame with the picture, cropping the sides (for the keeper, already vertical)."""
    image = Image.open(source).convert("RGB")
    scale = max(W / image.width, H / image.height)
    image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
    left, top = (image.width - W) // 2, (image.height - H) // 2
    image.crop((left, top, left + W, top + H)).save(out)


def frame(url, out):
    """A wide photo on top of a blurred, darker copy of itself, the way news Shorts show photos."""
    raw = out.with_suffix(".download")
    request = urllib.request.Request(url, headers={"User-Agent": "story-shorts/1.0"})
    with urllib.request.urlopen(request, timeout=120) as response:
        raw.write_bytes(response.read())
    photo = Image.open(raw).convert("RGB")
    raw.unlink()
    scale = max(W / photo.width, H / photo.height)
    back = photo.resize((round(photo.width * scale), round(photo.height * scale)), Image.LANCZOS)
    left, top = (back.width - W) // 2, (back.height - H) // 2
    back = back.crop((left, top, left + W, top + H)).filter(ImageFilter.GaussianBlur(28))
    back = ImageEnhance.Brightness(back).enhance(0.45)
    fit = min(W / photo.width, (H * 0.62) / photo.height)
    front = photo.resize((round(photo.width * fit), round(photo.height * fit)), Image.LANCZOS)
    back.paste(front, ((W - front.width) // 2, (H - front.height) // 2 - 40))
    back.save(out)
