"""Small Gemini REST client with retries. The key is only ever sent in a request header."""
import base64, json, time, urllib.error, urllib.request

from config import env

BASE = "https://generativelanguage.googleapis.com/v1beta"
STYLE = ("warm, suspenseful documentary storyteller speaking to one listener, unhurried and natural, "
         "curious, lowering the voice for the reveals")


def _post(url, body):
    request = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers={"x-goog-api-key": env("GEMINI_API_KEY"), "Content-Type": "application/json"})
    for wait in (20, 40, 80, None):
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if wait is None or error.code not in (429, 500, 502, 503, 504):
                raise SystemExit(f"Gemini HTTP {error.code}: {error.read().decode()[:400]}")
        except (urllib.error.URLError, TimeoutError) as error:
            if wait is None:
                raise SystemExit(f"Gemini unreachable: {error}")
        time.sleep(wait)


def ask_json(prompt, schema):
    model = env("GEMINI_MODEL", "gemini-3.1-flash-lite")
    reply = _post(f"{BASE}/models/{model}:generateContent", {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema}})
    return json.loads("".join(p.get("text", "") for p in reply["candidates"][0]["content"]["parts"]))


def speak(text, voice, out):
    reply = _post(f"{BASE}/interactions", {
        "model": "gemini-3.8-flash-tts",
        "input": [{"type": "user_input", "content": [{
            "type": "text", "text": text, "annotations": [{"type": "speech_metadata", "style": STYLE}]}]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice}]}})
    audio = [c for s in reply["steps"] if s.get("type") == "model_output"
             for c in s.get("content", []) if c.get("type") == "audio"]
    out.write_bytes(base64.b64decode(audio[-1]["data"]))
