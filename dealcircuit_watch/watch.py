"""Has Gemini watch DealCircuit's YouTube videos (picture and sound) and note what looks or sounds wrong.

Nothing is downloaded: each public YouTube link is handed to Gemini, which reads the video itself.
Results go to dealcircuit_watch/results/: one JSON file per video, plus results.json and summary.md.

  python dealcircuit_watch/watch.py                 # every video in videos.csv
  python dealcircuit_watch/watch.py --only ID1,ID2  # just these
  python dealcircuit_watch/watch.py --limit 5       # the first 5
  python dealcircuit_watch/watch.py --dry-run       # print what would be sent, call nothing
"""
import argparse, csv, json, os, sys, time, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
BASE = "https://generativelanguage.googleapis.com/v1beta"
PAUSE_SECONDS = 7  # stays under the free tier's requests-per-minute limit

PROMPT = """You are reviewing a video from DealCircuit, an Indian YouTube channel that posts Amazon tech deals.
Watch the whole video and listen to all of it. Judge it as a viewer scrolling YouTube Shorts on a phone would.

What the channel's records say about this video (may be wrong):
- Kind: {kind}
- Product or topic: {title}
- Deal price: {deal_price}
- MRP: {mrp}
- Discount: {discount}

Report only what you actually see and hear. Give timestamps as m:ss. Be specific and blunt.
Check especially:
1. The first 2 seconds: what is on screen, and would it stop someone scrolling?
2. The product image: is it clearly the product named, sharp, not stretched, not cut out badly, not see-through, not a lifestyle photo or ad graphic?
3. Every price, MRP and % off shown or spoken: write them down and say whether they agree with each other.
4. Text: is each piece readable on a phone? Is anything too small, overlapping, cut off or hidden?
5. Captions: do they read as sensible phrases, and match the voice?
6. Voice: male or female, accent, speed, clarity, robotic or natural, any mispronounced words or numbers.
7. Music: is there background music? Too loud or too quiet against the voice?
8. Sound effects: any whooshes, pops or dings? Any clipping, distortion, silence gaps or abrupt cut at the end?
9. Pacing: how often does the picture actually change? Does it feel static?
10. The ending: is there a clear call to action or end frame, or does it just stop?
"""

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        "first_two_seconds": {"type": "STRING"},
        "product_image": {"type": "OBJECT", "properties": {
            "matches_product": {"type": "BOOLEAN"}, "quality_ok": {"type": "BOOLEAN"}, "notes": {"type": "STRING"}},
            "required": ["matches_product", "quality_ok", "notes"]},
        "prices": {"type": "OBJECT", "properties": {
            "shown_or_spoken": {"type": "STRING"}, "consistent": {"type": "BOOLEAN"}, "notes": {"type": "STRING"}},
            "required": ["shown_or_spoken", "consistent", "notes"]},
        "text_readability": {"type": "STRING"},
        "captions": {"type": "STRING"},
        "voice": {"type": "OBJECT", "properties": {
            "gender": {"type": "STRING"}, "accent": {"type": "STRING"}, "pace": {"type": "STRING"},
            "natural": {"type": "BOOLEAN"}, "notes": {"type": "STRING"}},
            "required": ["gender", "pace", "natural", "notes"]},
        "music": {"type": "OBJECT", "properties": {
            "present": {"type": "BOOLEAN"}, "balance": {"type": "STRING"}, "notes": {"type": "STRING"}},
            "required": ["present", "notes"]},
        "sound_effects": {"type": "OBJECT", "properties": {
            "present": {"type": "BOOLEAN"}, "notes": {"type": "STRING"}}, "required": ["present", "notes"]},
        "audio_problems": {"type": "STRING"},
        "pacing": {"type": "STRING"},
        "ending": {"type": "STRING"},
        "duration_seconds": {"type": "NUMBER"},
        "issues": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "severity": {"type": "STRING", "enum": ["high", "medium", "low"]},
            "at": {"type": "STRING"}, "problem": {"type": "STRING"}},
            "required": ["severity", "problem"]}},
        "score_out_of_10": {"type": "NUMBER"},
    },
    "required": ["summary", "first_two_seconds", "product_image", "prices", "text_readability", "captions",
                 "voice", "music", "sound_effects", "audio_problems", "pacing", "ending", "issues", "score_out_of_10"],
}


class QuotaUsedUp(Exception):
    pass


def post(url, body, key):
    request = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    for wait in (30, 60, 120, None):
        try:
            with urllib.request.urlopen(request, timeout=600) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            detail = error.read().decode()[:500]
            if wait is None:
                if error.code == 429:
                    raise QuotaUsedUp(detail)
                raise RuntimeError(f"HTTP {error.code}: {detail}")
            if error.code not in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {error.code}: {detail}")
        except (urllib.error.URLError, TimeoutError) as error:
            if wait is None:
                raise RuntimeError(f"unreachable: {error}")
        time.sleep(wait)


def request_body(video):
    url = f"https://www.youtube.com/watch?v={video['video_id']}"
    config = {"responseMimeType": "application/json", "responseSchema": SCHEMA, "temperature": 0.2}
    if video["kind"] == "long":
        config["mediaResolution"] = "MEDIA_RESOLUTION_LOW"  # long videos: about a third of the tokens
    prompt = PROMPT.format(**{k: (video.get(k) or "not recorded") for k in ("kind", "title", "deal_price", "mrp", "discount")})
    return {"contents": [{"parts": [{"file_data": {"file_uri": url}}, {"text": prompt}]}], "generationConfig": config}


def watch(video, model, key):
    reply = post(f"{BASE}/models/{model}:generateContent", request_body(video), key)
    parts = reply["candidates"][0].get("content", {}).get("parts", [])
    result = json.loads("".join(p.get("text", "") for p in parts))
    result["usage"] = reply.get("usageMetadata", {})
    return result


def summarise(videos, results):
    done = [v for v in videos if v["video_id"] in results and "error" not in results[v["video_id"]]]
    def count(test):
        return sum(1 for v in done if test(results[v["video_id"]]))
    lines = [
        "# DealCircuit videos as Gemini saw and heard them", "",
        f"Watched: {len(done)} of {len(videos)}", "",
        f"- Product image wrong: {count(lambda r: not r['product_image']['matches_product'])}",
        f"- Product image poor quality: {count(lambda r: not r['product_image']['quality_ok'])}",
        f"- Prices disagree: {count(lambda r: not r['prices']['consistent'])}",
        f"- Background music present: {count(lambda r: r['music']['present'])}",
        f"- Sound effects present: {count(lambda r: r['sound_effects']['present'])}",
        f"- Voice sounds natural: {count(lambda r: r['voice'].get('natural'))}",
        f"- Input tokens used: {sum(results[v['video_id']].get('usage', {}).get('promptTokenCount', 0) for v in done)}",
        "", "| Video | Kind | Score | High-severity issues |", "|---|---|---|---|",
    ]
    for v in videos:
        r = results.get(v["video_id"])
        if not r:
            continue
        if "error" in r:
            lines.append(f"| {v['video_id']} {v['title'][:40]} | {v['kind']} | error | {r['error'][:80]} |")
            continue
        high = "; ".join(i["problem"] for i in r.get("issues", []) if i.get("severity") == "high")
        lines.append(f"| {v['video_id']} {v['title'][:40]} | {v['kind']} | {r.get('score_out_of_10')} | {high[:300]} |")
    (OUT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (OUT / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="", help="comma-separated video IDs")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--model", default=os.environ.get("WATCH_MODEL") or "gemini-3.1-flash-lite")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    videos = list(csv.DictReader(open(HERE / "videos.csv", encoding="utf-8")))
    only = {s.strip() for s in args.only.split(",") if s.strip()}
    if only:
        videos = [v for v in videos if v["video_id"] in only]
    if args.limit:
        videos = videos[:args.limit]
    print(f"{len(videos)} videos, model {args.model}")

    if args.dry_run:
        print(json.dumps(request_body(videos[0]), indent=1)[:3000])
        return

    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        sys.exit("GEMINI_API_KEY is not set")
    OUT.mkdir(parents=True, exist_ok=True)
    results = {}
    for n, video in enumerate(videos, 1):
        vid = video["video_id"]
        try:
            results[vid] = watch(video, args.model, key)
            print(f"[{n}/{len(videos)}] {vid} score {results[vid].get('score_out_of_10')}")
            print("RESULT " + json.dumps({"video_id": vid, **results[vid]}, ensure_ascii=False))  # full notes in the log too
        except QuotaUsedUp as error:
            print(f"Stopped at {vid}: Gemini's limit for today is used up ({error}). Run again tomorrow with the rest.")
            break
        except Exception as error:  # one bad video shouldn't stop the run
            results[vid] = {"error": str(error)}
            print(f"[{n}/{len(videos)}] {vid} error: {error}")
        (OUT / f"{vid}.json").write_text(json.dumps(results[vid], indent=1, ensure_ascii=False), encoding="utf-8")
        summarise(videos, results)
        time.sleep(PAUSE_SECONDS)
    summarise(videos, results)
    print((OUT / "summary.md").read_text(encoding="utf-8")[:2000])


if __name__ == "__main__":
    main()
