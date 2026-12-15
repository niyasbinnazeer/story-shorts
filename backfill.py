"""Puts earlier videos on the channel with the current style of title, description and tags.

  python backfill.py START_UTC GAP_HOURS FOLDER...

Each folder needs video.mp4 and review.txt (Topic, SCRIPT, FACT CHECK as make.py writes them). Clean videos are scheduled to
go public one GAP_HOURS apart from START_UTC (like 2026-12-15T07:00:00Z); flagged ones stay private. Telegram gets a summary.
"""
import re, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import notify_text
import youtube
import writer
from config import env
from listing import write_listing

SKIP = {"Voynich manuscript", "Iron pillar of Delhi"}  # already on the channel


def parts(review):
    topic = re.search(r"^Topic: (.+)$", review, re.M).group(1).strip()
    script = review.split("\nSCRIPT\n")[1].split("\n\nFACT CHECK")[0]
    return topic, script


def main():
    start = datetime.fromisoformat(sys.argv[1].replace("Z", "+00:00"))
    gap = timedelta(hours=float(sys.argv[2]))
    results, slot, seen = [], 0, set()
    for folder in map(Path, sys.argv[3:]):
        if not (folder / "video.mp4").exists():
            print("No video in", folder)
            continue
        topic, script = parts((folder / "review.txt").read_text())
        if topic in SKIP or topic in seen:
            print("Skipping", topic, "(already on the channel)")
            continue
        seen.add(topic)
        _, source = writer.article(topic)
        meta = writer.ask_json(writer.META_PROMPT.format(title=topic, script=script), writer.META)
        write_listing(folder, topic, meta, source)
        when = start + slot * gap
        got = youtube.upload(folder, publish_at=when.strftime("%Y-%m-%dT%H:%M:%SZ"))
        if got:
            video, visibility = got
            ist = when.astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b %H:%M")
            slot += visibility == "public"
            results.append(f"{meta['title']}\n  {'goes public ' + ist + ' IST' if visibility == 'public' else 'HELD as private (fact check flagged)'}\n"
                           f"  https://studio.youtube.com/video/{video}/edit")
    if results:
        print("\n".join(results))
        notify_text.send("Earlier videos added to the channel:\n\n" + "\n\n".join(results))


if __name__ == "__main__":
    main()
