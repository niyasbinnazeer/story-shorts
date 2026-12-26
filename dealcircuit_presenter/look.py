"""First look for the DealCircuit presenter sample. Costs nothing.

1. Has Gemini watch the reference Short Niyas shared (picture and sound, nothing downloaded) and describe it shot by shot.
2. Lists which Gemini image and video (Veo) models this key can use, without calling them.
"""
import json, os, sys, urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dealcircuit_watch.watch import post  # same retry helper

BASE = "https://generativelanguage.googleapis.com/v1beta"
REFERENCE = "https://www.youtube.com/watch?v=z1JLbisXeOs"
PROMPT = """Watch this whole YouTube Short and listen to all of it. I want to recreate its method, not copy it.
Describe it shot by shot. For each shot give: start and end time (m:ss), what is on screen, whether it is a screen
recording or generated footage, any person (real or AI, what they do with their hands, how a product is shown being
used), camera framing and movement, any on-screen text (quote it), and the exact words spoken.
Then list: every tool, website, model or setting named or shown, the steps of the method in order, any prices or credit
costs shown, and how realistic the generated people and products look (what gives away that they are AI, if anything).
Answer in plain English text, not JSON."""


def main():
    key = os.environ["GEMINI_API_KEY"]
    model = os.environ.get("WATCH_MODEL", "gemini-3.1-flash-lite")
    reply = post(f"{BASE}/models/{model}:generateContent", {
        "contents": [{"parts": [{"file_data": {"file_uri": REFERENCE}}, {"text": PROMPT}]}],
        "generationConfig": {"temperature": 0.2}}, key)
    text = "".join(p.get("text", "") for p in reply["candidates"][0].get("content", {}).get("parts", []))
    print("===== REFERENCE SHORT =====\n" + text + "\n===== END =====", flush=True)

    request = urllib.request.Request(f"{BASE}/models?pageSize=1000", headers={"x-goog-api-key": key})
    models = json.load(urllib.request.urlopen(request, timeout=60)).get("models", [])
    print("===== MODELS (image / video / tts) =====")
    for m in models:
        name = m["name"]
        if any(w in name for w in ("image", "veo", "tts", "banana", "imagen")):
            print(name, m.get("supportedGenerationMethods"))
    print("===== END =====")


if __name__ == "__main__":
    main()
