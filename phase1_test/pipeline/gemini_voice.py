"""Voiceover for the Remotion Shorts: a Gemini voice (Kore or Puck) in an Indian English style, a little slower than its default.

Each line is spoken in its own request, so the renderer knows exactly when every line starts.
If Gemini can't voice every line (quota or an outage), the whole Short falls back to Microsoft's
Indian English voice, so one video never mixes two voices.

Settings (environment): GEMINI_VOICE (used when no voice is passed in), VOICE_STYLE, VOICE_TEMPO (default 0.88; 1.0 = Gemini's own pace),
EDGE_FALLBACK_VOICE (default en-IN-NeerjaExpressiveNeural).
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path
from typing import Dict, List

BASE = "https://generativelanguage.googleapis.com/v1beta"
MAIN_MODEL = "gemini-3.8-flash-tts"
FALLBACK_MODELS = ["gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"]
STYLE = os.getenv(
    "VOICE_STYLE",
    "friendly, upbeat Indian tech deals host talking to one viewer, speaking with a natural Indian English accent, "
    "warm and clear, relaxed and unhurried",
)
GAP_SECONDS = 0.3
LEAD_SECONDS = 0.15


class QuotaOrOutage(Exception):
    pass


def _post(url: str, body: dict, key: str) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    for wait in (10, 25, None):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            # 429 is the free daily quota: waiting won't help, so move to the next model at once
            if e.code == 429 or wait is None or e.code not in (500, 502, 503, 504):
                raise QuotaOrOutage(f"HTTP {e.code}: {e.read().decode(errors='ignore')[:200]}")
        except (urllib.error.URLError, TimeoutError) as e:
            if wait is None:
                raise QuotaOrOutage(str(e))
        time.sleep(wait)
    raise QuotaOrOutage("no reply")


def _gemini_line(text: str, voice: str, out: Path, key: str) -> None:
    try:
        reply = _post(f"{BASE}/interactions", {
            "model": MAIN_MODEL,
            "input": [{"type": "user_input", "content": [{
                "type": "text", "text": text, "annotations": [{"type": "speech_metadata", "style": STYLE}]}]}],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": voice}]},
        }, key)
        audio = [c for s in reply.get("steps", []) if s.get("type") == "model_output"
                 for c in s.get("content", []) if c.get("type") == "audio"]
        if audio:
            out.write_bytes(base64.b64decode(audio[-1]["data"]))
            return
    except QuotaOrOutage as e:
        print(f"   voice note: {MAIN_MODEL} unavailable ({e})")
    for model in FALLBACK_MODELS:
        try:
            reply = _post(f"{BASE}/models/{model}:generateContent", {
                "contents": [{"parts": [{"text": f"Say this in a {STYLE} voice: {text}"}]}],
                "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                    "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}},
            }, key)
            parts = reply["candidates"][0].get("content", {}).get("parts")
            if not parts:
                continue
            with wave.open(str(out), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
                w.writeframes(base64.b64decode(parts[0]["inlineData"]["data"]))
            return
        except (QuotaOrOutage, KeyError, IndexError) as e:
            print(f"   voice note: {model} unavailable ({e})")
    raise QuotaOrOutage("every Gemini voice model is unavailable")


def _edge_line(text: str, voice: str, out: Path) -> None:
    import edge_tts

    async def run():
        await edge_tts.Communicate(text, voice, rate="-2%").save(str(out))

    asyncio.run(run())


def _tidy(src: Path, dst: Path, tempo: float) -> float:
    """Trims silence at both ends, sets the pace, evens the loudness; returns the length in seconds."""
    trim = "silenceremove=start_periods=1:start_threshold=-45dB"
    chain = f"{trim},areverse,{trim},areverse"
    if abs(tempo - 1.0) > 0.01:
        chain += f",atempo={tempo:.3f}"
    chain += ",afade=t=in:d=0.01,loudnorm=I=-14:TP=-1.5"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-af", chain, "-ar", "48000", str(dst)], check=True)
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(dst)])
    return float(out)


def make_voice_lines(lines: List[Dict[str, str]], out_dir: Path, voice: str = "", edge_voice: str = "") -> List[Dict]:
    """lines: [{text, say}] -> [{file, text, start, dur}] with files written to out_dir as line0.wav, line1.wav, ...

    voice / edge_voice: the Gemini voice and its Microsoft fallback (see pipeline/voice_rotation.py).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    key = os.getenv("GEMINI_API_KEY", "").strip()
    voice = voice or os.getenv("GEMINI_VOICE", "Kore")
    raw = [out_dir / f"raw{i}" for i in range(len(lines))]

    engine = "gemini"
    if key and key != "your_gemini_api_key_here":
        try:
            for i, line in enumerate(lines):
                _gemini_line(line["say"], voice, raw[i], key)
        except QuotaOrOutage as e:
            print(f"⚠️ Gemini voice unavailable ({e}); using Microsoft's Indian English voice for this Short.")
            engine = "edge"
    else:
        engine = "edge"

    tempo = float(os.getenv("VOICE_TEMPO", "0.88"))
    if engine == "edge":
        edge_voice = edge_voice or os.getenv("EDGE_FALLBACK_VOICE", "en-IN-NeerjaExpressiveNeural")
        for i, line in enumerate(lines):
            _edge_line(line["say"], edge_voice, raw[i])
        tempo = 1.0

    result, t = [], LEAD_SECONDS
    for i, line in enumerate(lines):
        dst = out_dir / f"line{i}.wav"
        dur = _tidy(raw[i], dst, tempo)
        raw[i].unlink(missing_ok=True)
        result.append({"file": dst.name, "text": line["text"], "start": round(t, 3), "dur": round(dur, 3)})
        t += dur + GAP_SECONDS
    print(f"✓ Voiceover: {engine} ({voice if engine == 'gemini' else 'edge'}), {t:.1f}s for {len(lines)} lines")
    return result
