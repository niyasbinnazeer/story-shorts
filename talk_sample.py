"""One-off test: the hooded Lantern Keeper speaking one line, made with a free public InfiniteTalk-style demo.

Tries free Hugging Face demos of open-source talking-video models one by one and sends the first clip that works to
the private Telegram review chat. Nothing goes to YouTube.
"""
import os, pathlib, shutil, sys, time

from gradio_client import Client, handle_file
from huggingface_hub import HfApi

from config import ROOT, VOICE, env
from gemini import speak
from web import post_form

LINE = ("Six tonnes of iron. Sixteen hundred years of rain. And still, almost no rust. "
        "Tonight, I'll show you why nobody can fully explain it.")
PROMPT = ("A hooded storyteller holds a glowing brass lantern and speaks to the camera, gesturing slowly with his free "
          "hand, the lantern flame flickering, cloak moving slightly, night, cinematic painting style")
SEARCHES = ["infinitetalk", "fantasytalking", "wan2.2 s2v", "multitalk", "talking avatar audio"]
OUT = ROOT / "outbox" / "talk-sample"


def video_in(result):
    items = result if isinstance(result, (list, tuple)) else [result]
    for item in items:
        if isinstance(item, dict):
            item = item.get("video") or item.get("value") or item.get("path") or ""
            if isinstance(item, dict):
                item = item.get("path", "")
        if isinstance(item, str) and item.lower().endswith((".mp4", ".webm", ".mov")) and os.path.exists(item):
            return item


def attempt(space, keeper, voice):
    client = Client(space, verbose=False)
    info = client.view_api(return_format="dict", print_info=False)
    for name, endpoint in info.get("named_endpoints", {}).items():
        params = endpoint.get("parameters", [])
        kinds = [p.get("component") for p in params]
        if kinds.count("Image") != 1 or kinds.count("Audio") < 1:
            continue
        args, audio_used = [], False
        for p in params:
            kind, label = p.get("component"), (p.get("label") or p.get("parameter_name") or "").lower()
            if kind == "Image":
                args.append(handle_file(str(keeper)))
            elif kind == "Audio" and not audio_used:
                args.append(handle_file(str(voice))); audio_used = True
            elif kind == "Textbox" and "prompt" in label and "negative" not in label:
                args.append(PROMPT)
            else:
                args.append(p.get("parameter_default") if p.get("parameter_has_default") else None)
        print(f"  trying {space} {name}", flush=True)
        job = client.submit(*args, api_name=name)
        found = video_in(job.result(timeout=1500))
        if found:
            return found
    return None


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    keeper, voice = ROOT / "channel" / "keeper.png", OUT / "line.wav"
    speak(LINE, VOICE, voice)
    api, seen = HfApi(), set()
    for term in SEARCHES:
        for space in api.list_spaces(search=term, sort="likes", limit=15):
            if space.id in seen:
                continue
            seen.add(space.id)
            try:
                stage = api.space_info(space.id).runtime.stage
            except Exception:
                continue
            if stage != "RUNNING":
                continue
            try:
                found = attempt(space.id, keeper, voice)
            except Exception as error:
                print(f"  {space.id} failed: {str(error)[:200]}", flush=True)
                continue
            if found:
                shutil.copy(found, OUT / "talking-keeper.mp4")
                send(space.id)
                return
    raise SystemExit("No free demo could make the clip today.")


def send(space):
    token, chat = env("TELEGRAM_BOT_TOKEN", ""), env("TELEGRAM_REVIEW_CHAT_ID", "")
    print("Made with", space)
    if token and chat.isdigit():
        post_form(f"https://api.telegram.org/bot{token}/sendVideo",
                  {"chat_id": chat, "caption": "SAMPLE, not on YouTube: the Lantern Keeper speaking one line "
                                               f"(free test with the open-source demo {space})"},
                  {"video": OUT / "talking-keeper.mp4"})


if __name__ == "__main__":
    main()
