"""The YouTube description and tags written next to each video."""
from config import MUSIC

CREDIT = ('Music: "{}" by Kevin MacLeod (incompetech.com)\nLicensed under Creative Commons: By Attribution 4.0\n'
          "https://creativecommons.org/licenses/by/4.0/")


def write_listing(box, topic, story, source):
    """story needs hook, hashtags (2) and tags; source is the Wikipedia address."""
    # YouTube shows the first line in search results, and three hashtags above the title.
    hashtags = [tag if tag.startswith("#") else "#" + tag for tag in story["hashtags"][:2]]
    hashtags += ["#UnsolvedMysteries", "#History", "#Shorts"]
    (box / "title.txt").write_text(story["title"] + "\n")
    part = {1: "Part 1 of 2. Part 2 comes out tomorrow on this channel.",
            2: "Part 2 of 2. Part 1 came out yesterday on this channel."}.get(story.get("part"))
    (box / "description.txt").write_text("\n\n".join([
        story["hook"], *([part] if part else []),
        "What do you think happened? Tell us in the comments.\nA new unsolved story every day: subscribe so you don't miss one.",
        f"Source: {source}",
        "The narration and painted pictures are AI-generated; the painted scenes are imagined, not historical records.",
        *(["Photos: " + "; ".join(story["photo_credits"])] if story.get("photo_credits") else []),
        CREDIT.format(MUSIC), " ".join(hashtags)]) + "\n")
    tags = [topic.lower() + " mystery", topic.lower()] + [t.lower() for t in story["tags"]]
    tags += ["unsolved mysteries", "history mysteries", "history shorts"]
    (box / "tags.txt").write_text("\n".join(dict.fromkeys(tags)) + "\n")
