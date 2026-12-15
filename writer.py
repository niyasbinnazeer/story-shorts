"""Turns a Wikipedia article into a scene-by-scene script, then checks the script against the article."""
import json, re, time, urllib.error, urllib.parse, urllib.request

from gemini import ask_json

CAMERAS = ["zoom-in", "zoom-out", "pan-left", "pan-right", "ken-burns", "drift-up"]
PARTICLES = ["mist", "light-rays", "sparkles"]


def _obj(**props):
    return {"type": "OBJECT", "properties": props, "required": list(props)}


STRING = {"type": "STRING"}
STORY = _obj(scenes={"type": "ARRAY", "items": _obj(text=STRING, prompt=STRING,
                                                    camera={"type": "STRING", "enum": CAMERAS},
                                                    particles={"type": "STRING", "enum": PARTICLES})})
META = _obj(title=STRING, hook=STRING, hashtags={"type": "ARRAY", "items": STRING},
            tags={"type": "ARRAY", "items": STRING})
CHECK = _obj(problems={"type": "ARRAY", "items": _obj(sentence=STRING, why=STRING, serious={"type": "BOOLEAN"})})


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
        n = words(story)
        found.append(f"the narration must be 90 to 115 words, not {n}: " +
                     (f"cut about {n - 100} words by dropping the least important details" if n > 115
                      else f"add about {100 - n} words"))
    return found


PROMPT = """Write a YouTube Short (about 55 seconds) telling the mystery or history of "{title}".

Use ONLY facts stated in the SOURCE below. Rules:
- English, plain spoken sentences, about 100 words in total (never more than 115), exactly 8 scenes of 10 to 14 words.
- Scene 1 is a hook that makes someone stop scrolling. It must be true.
- Word every theory as a theory ("one theory says", "may have"), including the sentences that follow it.
- Leave out any number or detail the source calls disputed or uncertain, or say that it is uncertain.
- The last scene ends with a question to the viewer.
- You may put <short pause> before a reveal. No other tags, no stage directions.
- Write years and large numbers as digits.
- prompt (per scene): an English description of one vertical illustration that fits that sentence, with the period,
  place, people, objects and light. Never ask for text, letters, maps with labels, gore or a real person's likeness.
  Repeat the description of recurring people or places so they look alike across scenes.
- Vary camera and particles between scenes.
{feedback}
SOURCE:
{source}
"""

# What the title, first line and tags are built on: YouTube's own help pages (only three hashtags show above the title,
# and over-tagging is penalised) and what the best-viewed history-mystery Shorts do (short, concrete, one clear hook).
META_PROMPT = """Write the YouTube title, description first line, hashtags and tags for this Short about "{title}".

- title: 35 to 60 characters. Honest: everything it claims must be in the SCRIPT. No emoji, no hashtags, no ALL CAPS
  words, no "The True Story of", no "You won't believe". Capitalise the main words but not small ones (of, the, a, in).
  Put the searchable name first, then ONE concrete, surprising fact from the script (a number, a place, an odd detail,
  or a question nobody can answer). The channel is already about mysteries, so do NOT use the words "mystery",
  "unsolved", "unidentified" or "unexplained" in the title; show the strangeness instead. Patterns (do not copy their facts):
  "Mary Celeste: Found Adrift With Nobody Aboard"   "Voynich Manuscript: The Book Nobody Can Read"
  "Flannan Isles: Three Keepers, One Empty Lighthouse"   "Antikythera Mechanism: A Computer From 2,000 Years Ago"
- hook: ONE sentence under 140 characters. It is the first line of the description and shows in search results, so it
  must name "{title}" and say what is still unanswered. Only facts from the script.
- hashtags: exactly 2, specific to this story (the name of the person, place, event or object, as one word starting
  with #, like #RoanokeColony). No generic ones: those are added for you.
- tags: 6 search phrases a viewer might type to find this story, lowercase, no #, like "voynich manuscript mystery".

SCRIPT:
{script}
"""

VERIFY = """You are a strict fact checker. List every sentence of the SCRIPT that states something the SOURCE does not
support, states a theory or legend as fact, or gets a number, date or name wrong. Storytelling questions and
atmosphere are fine. If everything is supported, return an empty list.

Set serious to true only if a viewer would come away believing something FALSE: a wrong number, date, name or place, a
theory or legend stated as fact, or a detail the source contradicts or does not contain. Set serious to false for
nitpicks: loose wording, omitted context, a true statement phrased a little differently from the source.

SCRIPT:
{script}

SOURCE:
{source}
"""


def write(title):
    """Returns (story, source url, serious problems, minor notes)."""
    source, url = article(title)
    feedback, best = "", None
    for _ in range(5):
        story = ask_json(PROMPT.format(title=title, source=source, feedback=feedback), STORY)
        problems = shape_problems(story)
        if not problems:
            script = "\n".join(s["text"] for s in story["scenes"])
            facts = ask_json(VERIFY.format(script=script, source=source), CHECK)["problems"]
            notes = [f"{p['sentence']} -- {p['why']}" for p in facts]
            serious = [f"{p['sentence']} -- {p['why']}" for p in facts if p["serious"]]
            # Prefer the draft with the fewest serious problems, then the fewest of any kind.
            if best is None or (len(serious), len(notes)) < (len(best[2]), len(best[1])):
                best = (story, notes, serious)
            problems = notes
        if not problems:
            break
        feedback = ("\nYour previous attempt is below. Keep it, and change only what is needed to fix these problems:\n- "
                    + "\n- ".join(problems) + "\nPREVIOUS ATTEMPT:\n" + json.dumps(story))
    if best is None:
        raise SystemExit("The script did not come out in the right shape: " + "; ".join(problems))
    story = best[0]
    script = "\n".join(s["text"] for s in story["scenes"])
    story.update(ask_json(META_PROMPT.format(title=title, script=script), META))
    # Only serious problems hold a video back; the rest are listed as notes.
    return story, url, best[2], [n for n in best[1] if n not in best[2]]
