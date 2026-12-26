"""One-off: make Indian English voiceover lines for the DealCircuit motion sample.

Prints each clip as base64 in the log (artifact downloads are not reachable from
where the sample is rendered). Safe to delete after use.
"""
import asyncio, base64, io, json, os, sys, time, urllib.request, wave

LINES = [
    "Sony XM5. Now just nineteen nine eighty nine.",
    "Thirty hours of battery.",
    "Eight mics that wipe out noise.",
    "A three minute charge, three hours of music.",
    "That is forty three percent off. You save over fifteen thousand rupees.",
    "Grab it from the link in bio.",
]


def emit(tag, i, data):
    print(f"CLIP {tag} {i} " + base64.b64encode(data).decode(), flush=True)


async def edge():
    import edge_tts
    for voice in ["en-IN-NeerjaExpressiveNeural", "en-IN-NeerjaNeural", "en-IN-PrabhatNeural"]:
        for i, t in enumerate(LINES):
            try:
                buf = b""
                async for ch in edge_tts.Communicate(t, voice, rate="+6%").stream():
                    if ch["type"] == "audio":
                        buf += ch["data"]
                emit("edge-" + voice, i, buf)
            except Exception as e:
                print("ERR edge", voice, i, repr(e)[:200], flush=True)


def gemini():
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        print("ERR gemini no key")
        return
    for voice in ["Kore", "Aoede"]:
        for i, t in enumerate(LINES):
            prompt = (
                "Read this in a warm, confident Indian English accent, like an upbeat "
                "Indian tech reviewer on YouTube. Natural pace, no drama: " + t
            )
            body = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
                },
            }
            for model in ["gemini-2.5-flash-preview-tts", "gemini-2.5-flash-tts"]:
                req = urllib.request.Request(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    data=json.dumps(body).encode(),
                    headers={"Content-Type": "application/json", "x-goog-api-key": key},
                )
                try:
                    with urllib.request.urlopen(req, timeout=120) as r:
                        res = json.load(r)
                    pcm = base64.b64decode(res["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
                    out = io.BytesIO()
                    with wave.open(out, "wb") as w:
                        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
                    emit("gemini-" + voice, i, out.getvalue())
                    break
                except urllib.error.HTTPError as e:
                    print("ERR gemini", model, voice, i, e.code, e.read()[:300], flush=True)
                except Exception as e:
                    print("ERR gemini", model, voice, i, repr(e)[:200], flush=True)
            time.sleep(7)


if __name__ == "__main__":
    asyncio.run(edge())
    gemini()
