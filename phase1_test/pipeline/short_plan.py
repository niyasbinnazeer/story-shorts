"""What one Short says and shows: a short hook, up to 3 features, the price, and the link in bio.

The plan feeds both the voice (pipeline/gemini_voice.py) and the Remotion renderer (pipeline/remotion_render.py).
Prices and savings are never written by the AI: they come from the checked deal data. The AI only words the
hook phrase and the features, and every number it uses must appear in the deal's own feature text.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from pipeline.deal_checks import display_name, price_number, product_type

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
CTA_LINE = "Grab it from the link in bio."

UNIT_WORDS = {
    "hours": "hrs", "hour": "hrs", "hrs": "hrs", "hr": "hrs", "h": "hrs",
    "minutes": "min", "minute": "min", "mins": "min", "min": "min",
    "mah": "mAh", "w": "W", "watt": "W", "watts": "W", "gb": "GB", "tb": "TB", "hz": "Hz",
    "mp": "MP", "db": "dB", "mm": "mm", "inch": "inch", "inches": "inch", "days": "days", "day": "days",
    "mics": "mics", "mic": "mics", "microphones": "mics", "meters": "m", "m": "m",
}
FEATURE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|min|mah|watts?|w|gb|tb|hz|mp|db|mm|inch(?:es)?|days?|mics?|microphones|meters|m)\b",
    re.I,
)


def inr(n: float) -> str:
    """19989 -> '₹19,989', 129999 -> '₹1,29,999' (Indian grouping)."""
    s = str(int(round(n)))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = f"{head},{tail}"
    return "₹" + s


def _say_price(n: float) -> str:
    return inr(n)[1:] + " rupees"


def _savings_words(save: float) -> str:
    save = int(round(save))
    if save >= 1000:
        nice = (save // 1000) * 1000
        return ("over " if save > nice else "") + f"{nice:,} rupees"
    if save >= 100:
        nice = (save // 100) * 100
        return ("over " if save > nice else "") + f"{nice} rupees"
    return f"{save} rupees"


def _brand_model(title: str) -> tuple[str, str]:
    name = display_name(title, max_chars=30)
    parts = name.split(" ", 1)
    brand, model = parts[0], (parts[1] if len(parts) > 1 else "")
    kind = product_type(title)
    # the label reads better as "SONY · WH-1000XM5" than "SONY · WH-1000XM5 HEADPHONES"
    if kind and model.lower().endswith(kind.lower()) and len(model) > len(kind):
        model = model[: -len(kind)].strip()
    return brand, model


def _features_from_text(features: str) -> List[Dict[str, str]]:
    """Without the AI: pick up to 3 '30 hours battery'-style items straight from the feature text."""
    out: List[Dict[str, str]] = []
    for item in re.split(r"[,;|\n•]+", features or ""):
        item = item.strip()
        m = FEATURE_RE.search(item)
        if not m:
            continue
        big, unit = m.group(1), UNIT_WORDS.get(m.group(2).lower(), m.group(2))
        rest = (item[: m.start()] + " " + item[m.end():]).strip(" -:")
        rest = re.sub(r"\s+", " ", rest)
        if not rest:
            continue
        text = rest if len(rest) <= 22 else rest[:22].rsplit(" ", 1)[0]
        out.append({"big": big, "unit": unit, "text": text.lower(), "say": item.rstrip(".") + "."})
        if len(out) == 3:
            break
    return out


def _numbers(s: str) -> List[str]:
    return re.findall(r"\d+(?:\.\d+)?", s or "")


def _grounded(feature: Dict[str, str], source: str) -> bool:
    """Every number shown or spoken for a feature must appear in the deal's own feature text."""
    src_nums = set(_numbers(source))
    shown = _numbers(feature.get("big", "")) + _numbers(feature.get("text", "")) + _numbers(feature.get("say", ""))
    return all(n in src_nums for n in shown)


def _ask_gemini(title: str, features: str) -> Optional[Dict[str, Any]]:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key or key == "your_gemini_api_key_here":
        return None
    prompt = f"""You write on-screen text and narration for a 15 second YouTube Short about one Amazon India tech deal.
Product: {title}
Key features (the ONLY facts you may use): {features or "not available"}

Return:
- short_name: how an Indian tech reviewer would say the product out loud, 2 to 4 words (brand + model), e.g. "Sony XM5", "boAt Airdopes 141".
- kicker: a stylish 2 to 4 word phrase shown above the price, no numbers, no price, e.g. "Flagship silence, now", "Pocket power, now", "Desk upgrade, now".
- features: up to 3 of the most buyer-relevant features, best first. Leave the list short or empty rather than guess.
  For each: big = the number or a short token from the features (max 4 characters, e.g. "30", "8", "IP68", "4K");
  unit = a short unit (max 5 characters, e.g. "hrs", "mAh", "W", "mics"), or "" if none;
  text = what it means in 2 to 4 lowercase words (max 20 characters), e.g. "of battery", "fast charging";
  say = one short natural spoken sentence of 3 to 8 words, e.g. "Thirty hours of battery."
Never invent a number, spec or claim that is not in the key features."""
    schema = {
        "type": "OBJECT",
        "properties": {
            "short_name": {"type": "STRING"},
            "kicker": {"type": "STRING"},
            "features": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "big": {"type": "STRING"},
                        "unit": {"type": "STRING"},
                        "text": {"type": "STRING"},
                        "say": {"type": "STRING"},
                    },
                    "required": ["big", "unit", "text", "say"],
                },
            },
        },
        "required": ["short_name", "kicker", "features"],
    }
    model = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema, "temperature": 0.7},
    }
    req = urllib.request.Request(
        f"{GEMINI_BASE}/models/{model}:generateContent",
        data=json.dumps(body).encode(),
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            reply = json.load(r)
        text = "".join(p.get("text", "") for p in reply["candidates"][0]["content"]["parts"])
        return json.loads(text)
    except (urllib.error.URLError, KeyError, IndexError, ValueError, TimeoutError) as e:
        print(f"Plan note: Gemini wording unavailable ({e}); using the deal's own feature text.")
        return None


def _clean_feature(f: Dict[str, Any]) -> Optional[Dict[str, str]]:
    big = str(f.get("big", "")).strip()[:4]
    unit = str(f.get("unit", "")).strip()[:5]
    text = re.sub(r"\s+", " ", str(f.get("text", "")).strip().lower())[:22]
    say = re.sub(r"\s+", " ", str(f.get("say", "")).strip())
    if not big or not text or not say:
        return None
    if not say.endswith((".", "!", "?")):
        say += "."
    return {"big": big, "unit": unit, "text": text, "say": say}


def build_short_plan(title: str, deal_price: str, original_price: str = "", discount: str = "", features: str = "") -> Dict[str, Any]:
    """Returns the plan for one Short. original_price/discount must already be checked (deal_checks.reconcile_prices)."""
    price = price_number(deal_price)
    if not price:
        raise ValueError(f"No usable price for {title!r}")
    mrp = price_number(original_price) if (original_price and discount) else None
    if mrp is not None and mrp <= price:
        mrp = None

    brand, model = _brand_model(title)
    ai = _ask_gemini(title, features) or {}

    short_name = re.sub(r"\s+", " ", str(ai.get("short_name", "")).strip()) or display_name(title, max_chars=30)
    kicker = re.sub(r"\s+", " ", str(ai.get("kicker", "")).strip()).rstrip(".")
    if not kicker or _numbers(kicker) or len(kicker) > 26:
        kicker = "Today's price drop"

    feats: List[Dict[str, str]] = []
    for f in ai.get("features", []) or []:
        clean = _clean_feature(f)
        if clean and _grounded(clean, features):
            feats.append(clean)
    if not feats:
        feats = _features_from_text(features)
    feats = feats[:3]

    lines: List[Dict[str, str]] = [
        {"text": f"{short_name}. Now just {inr(price)}.", "say": f"{short_name}. Now just {_say_price(price)}."}
    ]
    for f in feats:
        lines.append({"text": f["say"], "say": f["say"]})
    if mrp:
        pct = round((mrp - price) / mrp * 100)
        line = f"That is {pct} percent off. You save {_savings_words(mrp - price)}."
        lines.append({"text": line.replace(" percent", "%"), "say": line})
    else:
        lines.append({"text": "That's today's deal price on Amazon.", "say": "That's today's deal price on Amazon."})
    lines.append({"text": CTA_LINE, "say": CTA_LINE})

    return {
        "brand": brand,
        "model": model,
        "kicker": kicker,
        "price": price,
        "mrp": mrp,
        "features": [{"big": f["big"], "unit": f["unit"], "text": f["text"]} for f in feats],
        "lines": lines,
    }


def plan_script_text(plan: Dict[str, Any]) -> str:
    """The narration as one paragraph, for logs and the tracker."""
    return " ".join(l["text"] for l in plan["lines"])
