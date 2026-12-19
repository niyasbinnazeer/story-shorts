"""Tops up topics.txt when it is running low: Gemini suggests titles, Wikipedia confirms them.

  python refill.py            add topics only if fewer than LOW are waiting
  python refill.py --dry-run  show what would be added now, without saving
"""
import json, sys, time, urllib.parse, urllib.request

import make
from config import ROOT, env
from gemini import ask_json
from web import post_form

LOW, ADD = 14, 30        # two videos a day, so refill with about a week in hand
INDIA_LOW, INDIA_ADD = 7, 14  # topics_india.txt: about one India-linked video a day
MIN_BYTES = 8000         # shorter articles do not hold enough for a story

PROMPT = """Suggest 60 English Wikipedia article titles for short documentary videos about history and mysteries:
unsolved puzzles, lost places and people, strange events, ancient objects and inventions.

Rules:
- Exact titles of real articles, each with plenty of verifiable material.
- Each title must have a real story: something unexplained, or a startling episode with a twist.
- Events or objects from at least 60 years ago, or scientific signals and phenomena nobody has explained.
- Not animals, plants, parks, islands or places with no mystery; not diseases, famines or epidemics; no biographies
  of people who could still be alive.
- No crimes against identifiable victims, no living people, no wars or atrocities, no religious claims.
- Nothing from this list of topics already used:
{used}
"""
INDIA = """
- Every title must be about a place, object, event or puzzle in India or South Asia (India, Pakistan, Bangladesh,
  Sri Lanka, Nepal, Bhutan), such as lost cities, undeciphered scripts, strange natural events or ancient engineering.
"""
JUDGE = """You pick topics for a channel about mysteries and surprising history. From this list keep only the titles
where a viewer would stop scrolling: there is an open question or a startling true story. Drop ordinary places,
objects, natural features and instruments. Return the kept titles exactly as written.

{titles}
"""
SCHEMA = {"type": "OBJECT", "properties": {"titles": {"type": "ARRAY", "items": {"type": "STRING"}}},
          "required": ["titles"]}


def lookup(titles):
    """{asked title: (real title, article size, is a disambiguation page)} for the titles that exist."""
    found = {}
    for i in range(0, len(titles), 40):
        part = titles[i:i + 40]
        query = urllib.parse.urlencode({"action": "query", "prop": "info|pageprops", "ppprop": "disambiguation",
                                        "redirects": 1, "format": "json", "titles": "|".join(part)})
        request = urllib.request.Request(f"https://en.wikipedia.org/w/api.php?{query}",
                                         headers={"User-Agent": "story-shorts/1.0"})
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.load(response)["query"]
        moved = [{x["from"]: x["to"] for x in data.get(kind, [])} for kind in ("normalized", "redirects")]
        pages = {p["title"]: p for p in data["pages"].values()}
        for asked in part:
            real = asked
            for step in moved:
                real = step.get(real, real)
            page = pages.get(real)
            if page and "missing" not in page and "invalid" not in page:
                found[asked] = (real, page.get("length", 0), "disambiguation" in page.get("pageprops", {}))
        time.sleep(3)
    return found


def main():
    dry = "--dry-run" in sys.argv
    done = json.loads(make.HISTORY.read_text())
    refill(done, "topics.txt", LOW, ADD, "", dry, required=True)
    refill(done, "topics_india.txt", INDIA_LOW, INDIA_ADD, INDIA, dry, required=False)


def refill(done, name, low, add, extra, dry, required):
    waiting = make.waiting_topics(done, name)
    if len(waiting) >= low and not dry:
        print(f"{len(waiting)} topics waiting in {name}; no refill needed.")
        return
    used = list(done) + make.waiting_topics(done) + make.waiting_topics(done, "topics_india.txt")
    suggested = ask_json(PROMPT.format(used="\n".join(used)) + extra, SCHEMA)["titles"]
    taken = {real.lower() for real, _, _ in lookup(used).values()} | {t.lower() for t in used}
    new = []
    for asked, (real, size, ambiguous) in lookup(suggested).items():
        if size >= MIN_BYTES and not ambiguous and real.lower() not in taken:
            taken.add(real.lower())
            new.append(real)
    if new:  # a second, stricter look
        kept = set(ask_json(JUDGE.format(titles="\n".join(new)), SCHEMA)["titles"])
        new = [t for t in new if t in kept][:add]
    if dry:
        print(f"{len(new)} would be added to {name}:", *new, sep="\n  ")
        return
    if not new:
        if required:
            raise SystemExit("Topic refill found nothing new.")
        print(f"Topic refill found nothing new for {name}.")  # the other list keeps the videos coming
        return
    path = ROOT / name
    old = path.read_text().rstrip("\n") + "\n" if path.exists() else ""
    path.write_text(old + "\n".join(new) + "\n")
    print(f"Added {len(new)} topics to {name}.")
    token = env("STORY_BOT_TOKEN", "") or env("TELEGRAM_BOT_TOKEN", "")
    chat = env("TELEGRAM_REVIEW_CHAT_ID", "")
    if token and chat.isdigit():
        post_form(f"https://api.telegram.org/bot{token}/sendMessage", {
            "chat_id": chat, "text": f"Added {len(new)} new story topics. Delete any you do not want from "
                                     f"{name}:\n" + "\n".join(new)})


if __name__ == "__main__":
    main()
