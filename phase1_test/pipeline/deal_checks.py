"""Small checks that keep what a Short shows honest and readable.

- reconcile_prices: drops an MRP or discount that doesn't agree with the deal price,
  so a video never shows "41% OFF, Rs. 82, MRP Rs. 1,299".
- display_name / screen_name: a short product name that says what the thing is
  ("boAt Airdopes 219 Earbuds", not "boAt" or "Amazon Brand - Presto!").
- same_product_key: a loose key for spotting the same product posted again under a new ASIN.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

# How far the stated "% OFF" may be from the one the two prices give before we stop trusting it.
DISCOUNT_TOLERANCE_POINTS = 5


def price_number(value) -> Optional[float]:
    """'₹1,299' / 'Rs. 1,299.00' -> 1299.0; anything without digits -> None."""
    if value is None:
        return None
    text = str(value).replace(",", "")
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    return float(match.group(1)) if match else None


def reconcile_prices(deal_price, original_price, discount) -> Tuple[str, str, str]:
    """Returns (original_price, discount, note). Drops the MRP and discount when they contradict the price.

    note is empty when nothing changed, otherwise a one-line reason for the log.
    """
    price = price_number(deal_price)
    mrp = price_number(original_price)
    disc_match = re.search(r"(\d+(?:\.\d+)?)\s*%", str(discount or ""))
    stated = float(disc_match.group(1)) if disc_match else None

    if price is None or mrp is None:
        # Without both prices nothing on screen can be checked, so show the price alone.
        if stated is not None and mrp is None:
            return "", "", "no MRP to back the discount, showing the price alone"
        return (original_price or ""), (discount or ""), ""

    if price >= mrp:
        return "", "", f"price {price:g} is not below MRP {mrp:g}, showing the price alone"

    actual = round(100 * (1 - price / mrp))
    if stated is None:
        return original_price, f"{actual}% OFF", f"discount worked out from the two prices: {actual}%"
    if abs(actual - stated) > DISCOUNT_TOLERANCE_POINTS:
        return "", "", (f"stated {stated:g}% off but the prices give {actual}%, "
                        "so the MRP can't be trusted; showing the price alone")
    return original_price, discount, ""


# Words that say what a product is, checked in order (first hit wins).
PRODUCT_TYPES = [
    (r"\bneckband\b", "Neckband"),
    (r"\b(airdopes|tws|earbuds?|buds|ear ?buds)\b", "Earbuds"),
    (r"\b(earphones?|bassheads|in-ear)\b", "Earphones"),
    (r"\bheadphones?\b", "Headphones"),
    (r"\b(soundbar|speaker)\b", "Speaker"),
    (r"\bsmart ?watch|\bcolorfit\b|\bwatch\b", "Smartwatch"),
    (r"\bpower ?bank\b", "Power Bank"),
    (r"\b(charger|adapter|adaptor|travel adapter)\b", "Charger"),
    (r"\bcable\b", "Cable"),
    (r"\bmouse ?pad\b", "Mouse Pad"),
    (r"\bmouse\b", "Mouse"),
    (r"\bkeyboard\b", "Keyboard"),
    (r"\b(laptop stand|stand)\b", "Stand"),
    (r"\b(laptop sleeve|sleeve)\b", "Laptop Sleeve"),
    (r"\b(backpack|bag)\b", "Bag"),
    (r"\b(laptop|notebook|vivobook|ideapad|omnibook|primebook)\b", "Laptop"),
    (r"\b(tempered glass|screen guard|screen protector)\b", "Screen Guard"),
    (r"\b(back case|case|cover)\b", "Case"),
    (r"\b(smartphone|5g|phone)\b", "Phone"),
    (r"\b(pendrive|pen drive|flash drive)\b", "Pendrive"),
    (r"\b(mic|microphone)\b", "Mic"),
    (r"\bselfie stick|tripod\b", "Tripod"),
    (r"\b(ethernet|lan)\b", "LAN Cable"),
    (r"\b(led|lights?|bulb|lamp)\b", "Lights"),
]

FILLER = {"original", "compatible", "smartchoice", "amazon", "brand", "-", "|", "with", "for", "the", "and",
          "new", "launch", "2026", "2025", "premium", "latest", "wireless", "wired", "truly", "true", "in-ear", "in", "ear",
          "military-grade"}
DANGLING_END = {"to", "for", "with", "and", "or", "in", "on", "of", "by", "from", "at", "a", "an", "the"}


def product_type(title: str) -> str:
    low = (title or "").lower()
    for pattern, label in PRODUCT_TYPES:
        if re.search(pattern, low):
            return label
    return ""


def display_name(title: str, max_chars: int = 26) -> str:
    """Brand + model + what it is, in normal case, short enough for one line on screen."""
    clean = re.sub(r"[®™©]", "", title or "").replace("|", " ")
    clean = re.sub(r"^amazon brand\s*-\s*", "", clean, flags=re.I)
    clean = re.split(r"\s[-–]\s|\(|,", clean)[0]
    words = [w for w in clean.split() if w.strip()]
    kind = product_type(title)

    kept = []
    for word in words:
        if word.lower() in FILLER and kept:
            continue
        if len(" ".join(kept + [word])) > max_chars or len(kept) >= 4:
            break
        kept.append(word)

    def tidy(ws):
        ws = list(ws)
        while len(ws) > 1 and ws[-1].lower() in DANGLING_END:
            ws.pop()
        return ws

    kept = tidy(kept) or (words[:1] or ["Tech", "Deal"])
    name = " ".join(kept)
    if kind and not _already_says(name, kind):
        kind_words = kind.split()
        # "Xiaomi Power" + "Power Bank" -> "Xiaomi Power Bank"
        while kept and kept[-1].lower() == kind_words[0].lower():
            kept.pop()
        while len(kept) > 1 and len(" ".join(kept + kind_words)) > max_chars:
            kept = tidy(kept[:-1])
        name = " ".join(kept + kind_words)
    return name.strip()


def _already_says(name: str, kind: str) -> bool:
    low = name.lower()
    if kind.lower() in low:
        return True
    synonyms = {
        "Earbuds": ("buds", "airdopes"), "Earphones": ("earphone", "bassheads"),
        "Phone": ("narzo", "redmi", "iqoo", "iphone"), "Smartwatch": ("watch",),
        "Laptop": ("vivobook", "ideapad", "omnibook", "primebook", "laptop"),
    }
    return any(s in low for s in synonyms.get(kind, ()))


def screen_name(title: str) -> str:
    """The on-screen headline version of display_name (upper case, ASCII only)."""
    return re.sub(r"[^\x20-\x7E]", "", display_name(title)).upper().strip()


def same_product_key(title: str) -> str:
    """First four meaningful words, lower case: 'realme narzo 100 lite' for every narzo 100 Lite listing."""
    clean = re.sub(r"[^a-z0-9 ]", " ", (title or "").lower())
    words = [w for w in clean.split() if w not in {"amazon", "brand", "original", "new"}]
    return " ".join(words[:4])
