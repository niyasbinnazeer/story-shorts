"""Sends the newest finished video to your own Telegram chat for review, if a bot is configured.

  python notify.py             send the newest video
  python notify.py failed URL  say that today's run failed
"""
import json, os, sys

from config import ROOT, env
from web import post_form


def main():
    token = env("STORY_BOT_TOKEN", "") or env("TELEGRAM_BOT_TOKEN", "")
    chat = env("TELEGRAM_REVIEW_CHAT_ID", "")
    # Review copies go to a private chat only: a user's own chat ID is a positive number.
    if chat and not chat.isdigit():
        raise SystemExit("TELEGRAM_REVIEW_CHAT_ID must be your private chat ID, not a channel or group.")
    if sys.argv[1:2] == ["failed"]:
        if token and chat:
            post_form(f"https://api.telegram.org/bot{token}/sendMessage",
                      {"chat_id": chat, "text": "Today's story video run had a problem. Details: " + " ".join(sys.argv[2:])})
            print("Failure alert sent.")
        return
    boxes = sorted((ROOT / "outbox").glob("*/video.mp4"), key=lambda p: p.stat().st_mtime)
    if not (token and chat and boxes):
        print("Telegram not configured or nothing to send.")
        return
    box = boxes[-1].parent
    warning = "" if "no problems reported" in (box / "review.txt").read_text() else "FACT CHECK FLAGGED. "
    api = f"https://api.telegram.org/bot{token}"
    title = (box / "title.txt").read_text().strip()
    record = box / "youtube.txt"
    link, lead = "", os.environ.get("NOTIFY_LEAD") or "Review"
    if record.exists():
        video, visibility = (record.read_text().split() + ["private"])[:2]
        if visibility == "public":
            lead, link = "Published", f"\nLive: https://youtube.com/shorts/{video}\nTo take it down: https://studio.youtube.com/video/{video}/edit"
        else:
            lead, link = "Held back as private", f"\nTo publish: https://studio.youtube.com/video/{video}/edit"
    post_form(f"{api}/sendVideo", {"chat_id": chat, "caption": f"{warning}{lead}: {title}{link}"[:1000]},
              {"video": box / "video.mp4"})
    for name in ("description.txt", "review.txt"):
        post_form(f"{api}/sendDocument", {"chat_id": chat}, {"document": box / name})
    done = json.loads((ROOT / "history.json").read_text())
    lines = (line.strip() for line in (ROOT / "topics.txt").read_text().splitlines())
    left = sum(1 for line in lines if line and not line.startswith("#") and line not in done)
    if left <= 7:
        post_form(f"{api}/sendMessage", {"chat_id": chat, "text": f"Only {left} story topics left. Add more to topics.txt."})
    print("Sent to Telegram:", title)


if __name__ == "__main__":
    main()
