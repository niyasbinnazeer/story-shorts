"""Settings from config.json; relative paths are relative to this folder."""
import json, os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
_raw = json.loads((ROOT / "config.json").read_text())


def path(key):
    return Path(os.environ.get(key.upper() + "_DIR") or ROOT / _raw[key]).resolve()


ENV_FILE, COMPOSER, MFLUX = path("env_file"), path("composer"), path("mflux")
VOICE, MUSIC = _raw["voice"], _raw["music"]
# The narration language: "en" or "hi". STORY_LANGUAGE overrides config.json, for a test run.
LANGUAGE = os.environ.get("STORY_LANGUAGE") or _raw.get("language", "en")
# Whether the Lantern Keeper speaks the first and last lines on screen (made on Modal's GPU). STORY_KEEPER_TALKS=1
# turns it on for a test run; without the Modal keys the keeper stays a still picture.
KEEPER_TALKS = (os.environ.get("STORY_KEEPER_TALKS") or str(_raw.get("keeper_talks", ""))).lower() in ("1", "true")


def env(name, default=None):
    """A value from the environment (GitHub secrets) or the env file. Never printed."""
    if os.environ.get(name):
        return os.environ[name]
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            key, _, value = line.partition("=")
            if key.strip() == name:
                return value.strip().strip("\"'")
    if default is None:
        raise SystemExit(f"{name} not found in {ENV_FILE}")
    return default
