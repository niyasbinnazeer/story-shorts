"""The YouTube description and tags written next to each video."""
from config import LANGUAGE, MUSIC

CREDIT = ('Music: "{}" by Kevin MacLeod (incompetech.com)\nLicensed under Creative Commons: By Attribution 4.0\n'
          "https://creativecommons.org/licenses/by/4.0/")


# The fixed lines of the description, in the video's language. Music credits stay in English, as the licence asks.
TEXT = {
    "en": {"parts": {1: "Part 1 of 2. Part 2 comes out tomorrow on this channel.",
                     2: "Part 2 of 2. Part 1 came out yesterday on this channel."},
           "ask": "What do you think happened? Tell us in the comments.\n"
                  "A new unsolved story every day: subscribe so you don't miss one.",
           "source": "Source",
           "ai": "The narration and painted pictures are AI-generated; the painted scenes are imagined, "
                 "not historical records."},
    "hi": {"parts": {1: "दो भागों में से पहला भाग। दूसरा भाग कल इसी चैनल पर आएगा।",
                     2: "दो भागों में से दूसरा भाग। पहला भाग कल इसी चैनल पर आया था।"},
           "ask": "आपको क्या लगता है, असल में क्या हुआ था? कमेंट में बताइए।\n"
                  "हर दिन एक नई कहानी: सब्सक्राइब कीजिए ताकि कोई कहानी छूट न जाए।",
           "source": "स्रोत",
           "ai": "आवाज़ और पेंटिंग जैसी तस्वीरें AI से बनी हैं; पेंटिंग वाले दृश्य कल्पना हैं, ऐतिहासिक रिकॉर्ड नहीं।"},
}


def write_listing(box, topic, story, source):
    """story needs hook, hashtags (2) and tags; source is the Wikipedia address."""
    # YouTube shows the first line in search results, and three hashtags above the title.
    hashtags = [tag if tag.startswith("#") else "#" + tag for tag in story["hashtags"][:2]]
    hashtags += ["#UnsolvedMysteries", "#History", "#Shorts"] if LANGUAGE == "en" else ["#Hindi", "#History", "#Shorts"]
    (box / "title.txt").write_text(story["title"] + "\n", encoding="utf-8")
    words = TEXT[LANGUAGE]
    part = words["parts"].get(story.get("part"))
    (box / "description.txt").write_text("\n\n".join([
        story["hook"], *([part] if part else []),
        words["ask"],
        f"{words['source']}: {source}",
        words["ai"],
        *(["Photos: " + "; ".join(story["photo_credits"])] if story.get("photo_credits") else []),
        CREDIT.format(MUSIC), " ".join(hashtags)]) + "\n")
    tags = [topic.lower() + " mystery", topic.lower()] + [t.lower() for t in story["tags"]]
    tags += ["unsolved mysteries", "history mysteries", "history shorts"]
    (box / "tags.txt").write_text("\n".join(dict.fromkeys(tags)) + "\n")
