"""Turns a Wikipedia article into a scene-by-scene script, then checks the script against the article."""
import json, re, time, urllib.error, urllib.parse, urllib.request

from gemini import ask_json

CAMERAS = ["zoom-in", "zoom-out", "pan-left", "pan-right", "ken-burns", "drift-up"]
PARTICLES = ["mist", "light-rays", "sparkles"]


def _obj(**props):
    return {"type": "OBJECT", "properties": props, "required": list(props)}


STRING = {"type": "STRING"}
STORY = _obj(title=STRING, hook=STRING, hashtags={"type": "ARRAY", "items": STRING},
             scenes={"type": "ARRAY", "items": _obj(text=STRING, prompt=STRING,
                                                    camera={"type": "STRING", "enum": CAMERAS},
                                                    particles={"type": "STRING", "enum": PARTICLES})})
CHECK = _obj(problems={"type": "ARRAY", "items": _obj(sentence=STRING, why=STRING)})


def article(title):
    query = urllib.parse.urlencode({"action": "query", "prop": "extracts|info", "explaintext": 1, "inprop": "url",
                                    "redirects": 1, "format": "json", "titles": title})
    request = urllib.request.Request(f"https://en.wikipedia.org/w/api.php?{query}",
                                     headers={"User-Agent": "story-shorts/1.0"})
    for wait in (20, 60, None):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                page = next(iter(json.load(response)["query"]["pages"].values()))
            break
        except urllib.error.URLError:
            if wait is None:
                raise
            time.sleep(wait)
    if not page.get("extract"):
        raise SystemExit(f"No Wikipedia article called {title!r}")
    return page["extract"][:30000], page["fullurl"]


def words(story):
    return sum(len(re.sub(r"<[^>]*>", "", s["text"]).split()) for s in story["scenes"])


def shape_problems(story):
    found = []
    if len(story["scenes"]) != 8:
        found.append(f"there must be exactly 8 scenes, not {len(story['scenes'])}")
    if not 90 <= words(story) <= 120:
        found.append(f"the narration must be 90 to 115 words, not {words(story)}")
    return found


PROMPT = """Write a YouTube Short (about 55 seconds) telling the mystery or history of "{title}".

Use ONLY facts stated in the SOURCE below. Rules:
- English, plain spoken sentences, 90 to 115 words in total, exactly 8 scenes.
- Scene 1 is a hook that makes someone stop scrolling. It must be true.
- Word every theory as a theory ("one theory says", "may have"), including the sentences that follow it.
- Leave out any number or detail the source calls disputed or uncertain, or say that it is uncertain.
- The last scene ends with a question to the viewer.
- You may put <short pause> before a reveal. No other tags, no stage directions.
- Write years and large numbers as digits.
- title: under 70 characters, honest, no clickbait claims. hook: one sentence for the description.
- hashtags: 3 to 5, each starting with #.
- prompt (per scene): an English description of one vertical illustration that fits that sentence, with the period,
  place, people, objects and light. Never ask for text, letters, maps with labels, gore or a real person's likeness.
  Repeat the description of recurring people or places so they look alike across scenes.
- Vary camera and particles between scenes.
{feedback}
SOURCE:
{source}
"""

VERIFY = """You are a strict fact checker. List every sentence of the SCRIPT that states something the SOURCE does not
support, states a theory or legend as fact, or gets a number, date or name wrong. Storytelling questions and
atmosphere are fine. If everything is supported, return an empty list.

SCRIPT:
{script}

SOURCE:
{source}
"""


def write(title):
    """Returns (story, source url, unresolved problems)."""
    source, url = article(title)
    feedback, best = "", None
    for _ in range(3):
        story = ask_json(PROMPT.format(title=title, source=source, feedback=feedback), STORY)
        problems = shape_problems(story)
        if not problems:
            script = "\n".join(s["text"] for s in story["scenes"])
            facts = ask_json(VERIFY.format(script=script, source=source), CHECK)["problems"]
            notes = [f"{p['sentence']} -- {p['why']}" for p in facts]
            if best is None or len(notes) < len(best[1]):
                best = (story, notes)
            problems = notes
        if not problems:
            break
        feedback = ("\nYour previous attempt is below. Keep it, and change only what is needed to fix these problems:\n- "
                    + "\n- ".join(problems) + "\nPREVIOUS ATTEMPT:\n" + json.dumps(story))
    if best is None:
        raise SystemExit("The script did not come out in the right shape: " + "; ".join(problems))
    return best[0], url, best[1]
