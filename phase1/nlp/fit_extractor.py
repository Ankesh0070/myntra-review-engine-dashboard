"""
Phase 1 — Week 1 D2-D3: Fit-mention extractor.
Extracts sentences from reviews that discuss fit/sizing. Supports English + Hindi/Hinglish (EC-1.5).
"""
import re

FIT_KEYWORDS_EN = [
    "fit", "fits", "fitted", "fitting", "size", "sized", "sizing",
    "small", "large", "big", "tight", "loose", "snug", "baggy",
    "runs small", "runs large", "runs big", "true to size", "tts",
    "narrow", "wide", "roomy", "cramped", "oversized", "slim",
    "length", "short", "long", "shorter", "longer",
    "sleeve", "sleeves", "shoulder", "shoulders", "waist", "hip", "chest", "bust",
    "measurement", "measurements", "dimensions",
    "order size up", "size up", "size down",
]

FIT_KEYWORDS_HI = [
    "chhota", "chota", "bada", "badaa", "dhila", "dheela", "tight",
    "size sahi", "sahi size", "fitting sahi", "fitting theek",
    "bada nikla", "chhota nikla", "chota nikla", "loose hai", "tight hai",
    "napa", "naap", "size ka",
]

FIT_PATTERNS = [re.compile(r"\b" + re.escape(kw) + r"\b", re.IGNORECASE)
                for kw in FIT_KEYWORDS_EN + FIT_KEYWORDS_HI]

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def extract_fit_sentences(text):
    """Return list of sentences from `text` that mention fit/sizing."""
    if not text:
        return []
    sentences = SENTENCE_SPLIT.split(text)
    hits = []
    for s in sentences:
        s = s.strip()
        if len(s) < 8 or len(s) > 400:
            continue
        if any(p.search(s) for p in FIT_PATTERNS):
            hits.append(s)
    return hits


def has_fit_mention(text):
    return any(p.search(text or "") for p in FIT_PATTERNS)


if __name__ == "__main__":
    samples = [
        "The kurta is beautiful but runs small. I usually wear M but had to exchange for L.",
        "Delivery was fast. Product quality is okay.",
        "Bhai ye jeans bahut chhota nikla, size sahi nahi hai. Return kar diya.",
        "Fabric feels premium but the shoulder is too narrow for me, I'm 5'10 broad build.",
    ]
    for s in samples:
        print(f"[{'FIT' if has_fit_mention(s) else '---'}] {s}")
        for h in extract_fit_sentences(s):
            print(f"    → {h}")
