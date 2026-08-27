"""
Phase 1 — Week 1 D4-D5: Body-type signal parser.
Extracts self-reported body-type signals from review text.
Every field is nullable — reviews without signals return None values (EC-3.2).
"""
import re

HEIGHT_FT_IN = re.compile(r"(?:i(?:'m| am)?\s*)?(\d)['`]\s?(\d{1,2})(?:\"|inches?|in)?", re.I)
HEIGHT_CM = re.compile(r"\b(1[4-9]\d|2[0-1]\d)\s*cm\b", re.I)
WEIGHT_KG = re.compile(r"\b(\d{2,3})\s*kg\b", re.I)
SIZE = re.compile(r"\bsize\s+(XS|S|M|L|XL|XXL|XXXL|\d{2})\b", re.I)
SIZE_ORDERED = re.compile(r"\bordered\s+(?:size\s+)?(XS|S|M|L|XL|XXL|\d{2})\b", re.I)
BUILD = re.compile(r"\b(slim|skinny|athletic|medium build|average build|broad|muscular|plus size|chubby|healthy|petite)\b", re.I)

BUILD_NORMALIZE = {
    "slim": "slim", "skinny": "slim", "petite": "slim",
    "medium build": "medium", "average build": "medium", "athletic": "medium",
    "broad": "broad", "muscular": "broad", "plus size": "broad",
    "chubby": "broad", "healthy": "broad",
}


def parse(text):
    """Return dict with height_cm, weight_kg, size, build (any/all may be None)."""
    if not text:
        return _empty()
    height_cm = _height(text)
    weight = WEIGHT_KG.search(text)
    size_m = SIZE.search(text) or SIZE_ORDERED.search(text)
    build_m = BUILD.search(text)
    return {
        "height_cm": height_cm,
        "weight_kg": int(weight.group(1)) if weight else None,
        "size": size_m.group(1).upper() if size_m else None,
        "build": BUILD_NORMALIZE.get(build_m.group(1).lower()) if build_m else None,
    }


def _height(text):
    m = HEIGHT_FT_IN.search(text)
    if m:
        ft = int(m.group(1))
        inch = int(m.group(2))
        if 3 <= ft <= 7 and 0 <= inch <= 11:
            return round(ft * 30.48 + inch * 2.54)
    m = HEIGHT_CM.search(text)
    if m:
        return int(m.group(1))
    return None


def _empty():
    return {"height_cm": None, "weight_kg": None, "size": None, "build": None}


def has_any_signal(parsed):
    return any(v is not None for v in parsed.values())


if __name__ == "__main__":
    tests = [
        "I'm 5'6\", 62 kg, medium build. Ordered size M, fits perfectly.",
        "Bought size L, I'm 170 cm and 75 kg. Runs small.",
        "Great fabric, loved it.",
        "5'10 broad shoulders, size XL was tight in the chest.",
        "Petite build (5'2\"), size S was too baggy.",
    ]
    for t in tests:
        print(f"{parse(t)}  ← {t}")
