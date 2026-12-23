"""Turns a Wikipedia article into a scene-by-scene script, then checks the script against the article."""
import json, re, time, urllib.error, urllib.parse, urllib.request, zlib

from config import LANGUAGE
from gemini import ask_json

CAMERAS = ["zoom-in", "zoom-out", "pan-left", "pan-right", "ken-burns", "drift-up"]
PARTICLES = ["mist", "light-rays", "sparkles"]


def _obj(**props):
    return {"type": "OBJECT", "properties": props, "required": list(props)}


STRING = {"type": "STRING"}
STORY = _obj(scenes={"type": "ARRAY", "items": _obj(text=STRING, prompt=STRING, detail=STRING,
                                                    camera={"type": "STRING", "enum": CAMERAS},
                                                    particles={"type": "STRING", "enum": PARTICLES})})
META = _obj(title=STRING, hook=STRING, screen_hook=STRING, hashtags={"type": "ARRAY", "items": STRING},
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


# Openers that make viewers swipe away before the story starts.
WEAK_OPENERS = re.compile(r"^(have you ever|did you know|what if|imagine|welcome|hello|hi\b|today|in this video|"
                          r"this is|here is|here's|let me|meet|the story of|the mystery of|lantern|unsolved)", re.I)
WEAK_WORDS = re.compile(r"\b(mystery|mysterious|unsolved|unexplained|lantern|subscribe)\b", re.I)


# The same slow openers and give-away words in Hindi.
WEAK_OPENERS_HI = re.compile(r"^(क्या आपने कभी|क्या आप जानते|सोचिए|कल्पना कीजिए|नमस्ते|नमस्कार|आज|इस वीडियो में|"
                             r"यह कहानी|ये कहानी|लैंटर्न|लालटेन)")
WEAK_WORDS_HI = re.compile(r"(रहस्य|रहस्यमय|रहस्यमयी|अनसुलझ|लैंटर्न|लालटेन|सब्सक्राइब)")
SPELLED_NUMBER_HI = re.compile(r"(?<!\S)(सौ|हज़ार|हजार|लाख|करोड़|बीस|तीस|चालीस|पचास|साठ|सत्तर|अस्सी|नब्बे|ग्यारह|बारह|तेरह|"
                               r"चौदह|पंद्रह|सोलह|सत्रह|अठारह|उन्नीस)(?!\S)")
SPELLED_NUMBER = re.compile(r"\b(hundred|thousand|million|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
                            r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen)\b", re.I)


def plain(text):
    return re.sub(r"<[^>]*>\s*", "", text).strip()


def hook_problems(story, title, part=None):
    """The first and last lines carry the video: the first stops the scroll, the last brings comments."""
    found = []
    first, last = plain(story["scenes"][0]["text"]), plain(story["scenes"][-1]["text"])
    name = re.sub(r"\s*\(.*\)$", "", title).lower()
    if (WEAK_OPENERS.match(first) or WEAK_OPENERS_HI.match(first) or first.lower().startswith(name)
            or first.lower().startswith("the " + name)):
        found.append(f"scene 1 starts with a slow opener ({first[:40]!r}): start with the strange fact itself, "
                     "not the name of the topic, a greeting or a question like 'Have you ever'")
    if WEAK_WORDS.search(first) or WEAK_WORDS_HI.search(first):
        found.append("scene 1 must not use the words mystery, mysterious, unsolved, unexplained, Lantern or subscribe: "
                     "show the strangeness with the fact instead")
    if "<" in story["scenes"][0]["text"]:
        found.append("scene 1 must not contain a pause tag; it is spoken straight away")
    if part == 1:
        if last.endswith("?"):
            found.append("this is part 1: the last scene must end on a cliffhanger statement, not a question")
    elif not last.endswith("?"):
        found.append("the last scene must end with a question to the viewer")
    if re.search(r"\b(subscribe|like and|comment below|let us know|in the comments)\b", last, re.I):
        found.append("the last scene must not ask for likes, subscribes or comments; ask about the story itself")
    return found


# Words for about 30 seconds of narration: (fewest, aim, most). Hindi uses more, shorter words for the same time
# (का, की, में, है), and a Hindi draft kept landing at about 83 words when held to the English 80.
LENGTH = {"en": (60, 70, 80), "hi": (65, 80, 95)}
SCENE_WORDS = {"en": "7 to 10", "hi": "8 to 12"}


def shape_problems(story):
    found = []
    if len(story["scenes"]) != 8:
        found.append(f"there must be exactly 8 scenes, not {len(story['scenes'])}")
    # About 30 seconds: short Shorts are watched to the end more often, and that decides how far YouTube shows them.
    # The narration check compares the script with what the speech recogniser hears, and it writes numbers as digits:
    # "one hundred twenty nine" in a script against "129" heard was enough to fail all three takes.
    all_text = " ".join(plain(sc["text"]) for sc in story["scenes"])
    spelled = SPELLED_NUMBER.findall(all_text) + SPELLED_NUMBER_HI.findall(all_text)
    if spelled:
        found.append(f"write every number as digits (like 129 or 1845), not in words: {', '.join(sorted(set(spelled)))}")
    least, target, most = LENGTH[LANGUAGE]
    if not least <= words(story) <= most + 2:
        n = words(story)
        found.append(f"the narration must be {least} to {most} words, not {n}: " +
                     (f"cut about {n - target} words by dropping the least important details" if n > most
                      else f"add about {target - n} words"))
    return found


PROMPT = """Write a YouTube Short (about 30 seconds) telling the mystery or history of "{title}".

Use ONLY facts stated in the SOURCE below. Rules:
- {language}, plain spoken sentences, about {target} words in total (never more than {most}), exactly 8 scenes of
  {scene_words} words.
  Short and fast: one fact per scene, no filler.
- Scene 1 is the hook, spoken in the first second with nothing before it: no greeting, no channel name, no topic
  name first, no "Have you ever" or "Did you know", no "mystery" or "unsolved". Open on the single strangest concrete
  fact in the SOURCE, so the strange part comes within the first 8 words. It must be true and must not give the
  answer away. This video's opening style: {opening}
- Scenes 2 to 7 explain who, where and when, then add clues and turns ("but", "then"), each raising a new question.
  Never resolve what the source leaves open, and keep the most puzzling unanswered detail for the end.
- Word every theory as a theory ("one theory says", "may have"), including the sentences that follow it.
- Leave out any number or detail the source calls disputed or uncertain, or say that it is uncertain.
- The last scene names what is still unanswered and ends with a question to the viewer about the story itself,
  never a request to like, subscribe or comment. This video's ending style: {ending}
- You may put <short pause> before a reveal. No other tags, no stage directions.
- Write years and large numbers as digits.
- prompt (per scene): an English description of one vertical illustration that fits that sentence, with the period,
  place, people, objects and light. Never ask for text, letters, maps with labels, gore or a real person's likeness.
  Repeat the description of recurring people or places so they look alike across scenes.
- detail (per scene): a second illustration for the same sentence, shown halfway through it: a close-up of a
  different subject from prompt (a hand, a face, an object, a clue, a detail of the place) in the same period and
  light, with the same rules. Together the two pictures should feel like two camera shots of one moment.
- Vary camera and particles between scenes.
{part}{feedback}
SOURCE:
{source}
"""

# Two-part stories: part 1 stops at a turning point and part 2 comes the next day, so viewers have a reason to come back
# and to subscribe. Each part is a full Short of its own with the same rules as any other.
PART_1 = """
THIS IS PART 1 OF 2. Tell only the first half of the story: the strange opening fact, who, where and when, and the
first clues. Stop at the biggest turning point, and keep the rest of the SOURCE for part 2. The last scene ends on a
cliffhanger STATEMENT (not a question) that makes the viewer need to know what happened next. Do not say "part 2",
"tomorrow" or "follow"; that is added for you. This overrides the ending style above.
"""
PART_2 = """
THIS IS PART 2 OF 2. Part 1, below, was posted yesterday. Scene 1 picks up from part 1's cliffhanger in one strong
sentence that also works for someone who did not see part 1 (the same rules for scene 1 apply). Then tell the second
half: what happened next, the later clues and the theories. Do not retell anything else from part 1. End as the ending
style above says, with a question.
PART 1 SCRIPT:
{previous}
"""


# Each video gets one opening and one ending style, taking turns by episode number, so back-to-back videos never open
# or end the same way and the channel does not sound templated. A rerun of the same topic gets the same style. The examples show the shape only; the facts must come from the SOURCE.
OPENINGS = [
    'the impossible detail. State the strangest fact flatly, as if it were ordinary. Shape: "Nine hikers cut their '
    'tent open from the inside, then walked into the snow."',
    'the number. Lead with the one number that makes the story strange. Shape: "For 600 years, nobody has read a '
    'single word of this book."',
    'the scene. Drop the viewer into the moment in the present tense. Shape: "The ship is sailing on its own. The '
    'only lifeboat is gone. Nobody is on board."',
    'the contradiction. Two true facts that should not both be possible. Shape: "This iron pillar has stood in the '
    'rain for centuries, and it still has barely any rust."',
    'the last known moment. What was last seen or heard before it went quiet. Shape: "The last radio call came at '
    '8:43 in the morning. Then, nothing."',
]
ENDINGS = [
    'pick a side. Name two or three explanations from the SOURCE (as theories) and ask which one the viewer believes.',
    'the one loose thread. Point at the single detail that no theory explains, and ask what explains it.',
    'what is left today. Say what still exists or is still being searched, and ask what the viewer thinks it means.',
    'put the viewer there. Ask what the viewer would have done, or where they would look next.',
]


def styles(title, episode=None):
    pick = zlib.crc32(title.encode()) if episode is None else episode
    return OPENINGS[pick % len(OPENINGS)], ENDINGS[pick % len(ENDINGS)]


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
- screen_hook: 2 to 4 words, at most 18 characters including spaces, shown in big letters over the first 2 seconds
  while the first line is spoken. A punchy fragment of the strangest fact, in different words from the first line,
  like "1,600 YEARS. NO RUST." or "NOBODY CAN READ IT". Only facts from the script.
- hook: ONE sentence under 140 characters. It is the first line of the description and shows in search results, so it
  must name "{title}" and say what is still unanswered. Only facts from the script.
- hashtags: exactly 2, specific to this story (the name of the person, place, event or object, as one word starting
  with #, like #RoanokeColony). No generic ones: those are added for you.
- tags: 6 search phrases a viewer might type to find this story, lowercase, no #, like "voynich manuscript mystery".

SCRIPT:
{script}
"""

# For a Hindi video the listing is Hindi too; these lines are added to META_PROMPT and take priority over it.
META_HINDI = """
THE VIDEO IS IN HINDI. Write title, screen_hook and hook in Hindi, in Devanagari letters (not Hindi written in
English letters), in everyday spoken Hindi. In the title only the searchable name may be in English letters, if that
is how Indian viewers would type it; every other word of the title is in Devanagari. The title rules above still apply (the words for mystery or unsolved in Hindi, like रहस्य or अनसुलझा, are not allowed
either). screen_hook: 2 to 4 Hindi words, at most 24 characters. hashtags: one in English letters and one in Hindi.
tags: 3 in Hindi and 3 in English.
"""

# The title, the description's first line and the screen text must not promise more than the video says.
LISTING_CHECK = """List every claim in the TITLE, HOOK or SCREEN TEXT below that the SCRIPT does not say: a number,
an event, a cause or a detail that is not in the script, or one that is stronger than the script (the script says
people left over years, the title says they vanished overnight). A fair short summary of the script is fine. If every
claim is in the script, return an empty list. Set serious to true for every claim not in the script.

TITLE: {title}
HOOK: {hook}
SCREEN TEXT: {screen_hook}

SCRIPT:
{script}
"""


def listing_problems(listing, script):
    """What is wrong with a title, hook and screen text: a Hindi title in English letters, or a claim not in the script."""
    problems = []
    if LANGUAGE == "hi" and len(re.findall(r"[\u0900-\u097f]", listing.get("title", ""))) < 6:
        problems.append("title: write it in Devanagari letters, not in English letters")
    checked = ask_json(LISTING_CHECK.format(script=script, title=listing.get("title", ""),
                                            hook=listing.get("hook", ""),
                                            screen_hook=listing.get("screen_hook", "")), CHECK)["problems"]
    problems += [f"{p['sentence']} -- {p['why']}" for p in checked]
    return problems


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


# How the script's language is described to the writer. Hindi is everyday spoken Hindi, the way popular Hindi
# story channels speak, so the narration sounds natural to Indian viewers.
LANGUAGE_RULES = {
    "en": "English",
    "hi": ("Hindi in Devanagari script (the text field only: prompt and detail stay in English). Everyday spoken "
           "Hindi as on popular Hindi YouTube story channels: simple, natural words, not formal or Sanskrit-heavy, "
           "with place and people names as Indian viewers say them"),
}


def write(title, episode=None, part=None, previous=""):
    """Returns (story, source url, serious problems, minor notes). episode picks the opening and ending style.
    part is None for a single video, or 1 or 2 for a two-part story; previous is part 1's script, for part 2."""
    source, url = article(title)
    feedback, best = "", None
    opening, ending = styles(title, episode)
    part_text = PART_1 if part == 1 else PART_2.format(previous=previous) if part == 2 else ""
    for _ in range(5):
        story = ask_json(PROMPT.format(title=title, source=source, feedback=feedback, opening=opening, ending=ending,
                                       part=part_text, language=LANGUAGE_RULES[LANGUAGE],
                                       target=LENGTH[LANGUAGE][1], most=LENGTH[LANGUAGE][2],
                                       scene_words=SCENE_WORDS[LANGUAGE]), STORY)
        problems = shape_problems(story)
        if not problems:
            hooks = hook_problems(story, title, part)
            script = "\n".join(s["text"] for s in story["scenes"])
            facts = ask_json(VERIFY.format(script=script, source=source), CHECK)["problems"]
            notes = [f"{p['sentence']} -- {p['why']}" for p in facts]
            serious = [f"{p['sentence']} -- {p['why']}" for p in facts if p["serious"]]
            # Prefer the draft with the fewest serious problems, then the weakest-hook problems, then the fewest notes.
            # A weak hook never stops a video on its own; it is retried and then listed for review.
            if best is None or (len(serious), len(hooks), len(notes)) < (len(best[2]), len(best[3]), len(best[1])):
                best = (story, notes, serious, hooks)
            problems = hooks + notes
        if not problems:
            break
        feedback = ("\nYour previous attempt is below. Keep it, and change only what is needed to fix these problems:\n- "
                    + "\n- ".join(problems) + "\nPREVIOUS ATTEMPT:\n" + json.dumps(story))
    if best is None:
        raise SystemExit("The script did not come out in the right shape: " + "; ".join(problems))
    story = best[0]
    if part == 1:  # said the same way every time, so viewers learn it
        # Spelled out: the speech check hears "two", and a digit here made it miss the match.
        story["scenes"][-1]["text"] = story["scenes"][-1]["text"].rstrip() + (
            " Part two, tomorrow." if LANGUAGE == "en" else " दूसरा भाग, कल।")
    script = "\n".join(s["text"] for s in story["scenes"])
    meta = META_PROMPT.format(title=title, script=script)
    if LANGUAGE == "hi":
        meta += META_HINDI
    last, best_listing = None, None
    for _ in range(3):
        listing = ask_json(meta + feedback_for_listing(last), META)
        problems = listing_problems(listing, script)
        last = (listing, problems)
        if best_listing is None or len(problems) < len(best_listing[1]):
            best_listing = last
        if not problems:
            break
    story.update(best_listing[0])
    listing_notes = [f"listing: {p}" for p in best_listing[1]]
    if part:
        story["title"] = f"{story['title'].strip()} ({'Part' if LANGUAGE == 'en' else 'भाग'} {part})"
        story["part"] = part
    # The title card wraps letter by letter, so a long one would break words; leave it out rather than break them.
    story["screen_hook"] = story.get("screen_hook", "").strip().upper()
    if len(story["screen_hook"]) > (20 if LANGUAGE == "en" else 26):  # Hindi vowel signs count as characters
        story["screen_hook"] = ""
    # Only serious problems hold a video back; the rest are listed as notes.
    return story, url, best[2], ([f"hook: {h}" for h in best[3]] + [n for n in best[1] if n not in best[2]]
                                 + listing_notes)


def feedback_for_listing(last):
    """The previous listing and what was wrong with it, so the next try fixes only that."""
    if last is None:
        return ""
    return ("\nYour previous attempt is below. Fix these problems and keep the rest:\n- " + "\n- ".join(last[1])
            + "\nPREVIOUS ATTEMPT:\n" + json.dumps(last[0], ensure_ascii=False))
