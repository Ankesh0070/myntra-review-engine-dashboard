"""
Phase 1 — Week 1 D3-D4: Aspect classification.
Tags a fit-relevant sentence with one or more aspects and a polarity signal.
"""
import re

ASPECTS = {
    "fit_accuracy": [
        "fit", "fits", "fitted", "fitting", "true to size", "tts",
        "runs small", "runs large", "runs big", "size up", "size down",
        "size sahi", "sahi size", "chhota", "chota", "bada", "badaa",
    ],
    "fabric_quality": [
        "fabric", "material", "cloth", "cotton", "polyester", "linen",
        "cheap", "premium", "quality", "thin", "thick", "sheer", "flimsy",
        "kapda", "kapada",
    ],
    "color_accuracy": [
        "color", "colour", "shade", "faded", "different color", "not as shown",
        "picture mein", "photo mein", "colour different",
    ],
    "sleeve_length": [
        "sleeve", "sleeves", "half sleeve", "full sleeve", "sleeveless",
    ],
    "length": [
        "length", "short", "long", "shorter", "longer", "too short", "too long",
        "chhota nikla", "bada nikla",
    ],
    "material_feel": [
        "soft", "rough", "itchy", "comfortable", "uncomfortable", "breathable",
        "hot", "sweaty", "smooth", "scratchy",
    ],
    "stitching": [
        "stitch", "stitching", "seam", "thread", "loose thread", "coming apart",
        "silai",
    ],
}

POSITIVE_CUES = [
    "good", "great", "nice", "perfect", "love", "loved", "excellent",
    "amazing", "beautiful", "comfortable", "soft", "premium",
    "true to size", "tts", "fits well", "size sahi", "sahi hai",
    "acha", "achha", "badhiya", "mast",
]

NEGATIVE_CUES = [
    "bad", "poor", "worst", "terrible", "cheap", "flimsy", "hate",
    "runs small", "runs large", "runs big", "too tight", "too loose",
    "too short", "too long", "faded", "not as shown", "returned", "exchange",
    "chhota", "chota", "bada", "dhila", "kharab", "bakwas", "ghatiya",
    "uncomfortable", "itchy", "rough",
]

_ASPECT_PATTERNS = {a: [re.compile(r"\b" + re.escape(k) + r"\b", re.I) for k in kws]
                    for a, kws in ASPECTS.items()}
_POS = [re.compile(r"\b" + re.escape(c) + r"\b", re.I) for c in POSITIVE_CUES]
_NEG = [re.compile(r"\b" + re.escape(c) + r"\b", re.I) for c in NEGATIVE_CUES]


def classify(sentence):
    """Return {aspect: polarity} for each aspect matched. Polarity ∈ {pos, neg, neutral}."""
    if not sentence:
        return {}
    matched = {}
    for aspect, patterns in _ASPECT_PATTERNS.items():
        if any(p.search(sentence) for p in patterns):
            matched[aspect] = polarity(sentence)
    return matched


def polarity(sentence):
    pos_hits = sum(1 for p in _POS if p.search(sentence))
    neg_hits = sum(1 for n in _NEG if n.search(sentence))
    if neg_hits > pos_hits:
        return "neg"
    if pos_hits > neg_hits:
        return "pos"
    return "neutral"


def fit_direction(sentence):
    """Return 'small' / 'large' / None for fit_accuracy sentences."""
    s = sentence.lower()
    if any(k in s for k in ["runs small", "too tight", "size up", "chhota", "chota"]):
        return "small"
    if any(k in s for k in ["runs large", "runs big", "too loose", "size down", "bada", "dhila"]):
        return "large"
    if "true to size" in s or "tts" in s or "size sahi" in s or "sahi hai" in s:
        return "true"
    return None


if __name__ == "__main__":
    tests = [
        "The kurta runs small, I had to size up.",
        "Fabric is premium and stitching is perfect.",
        "Color is completely different from the photo, faded on arrival.",
        "Bhai ye jeans bahut chhota nikla, kapda bhi ghatiya hai.",
        "Perfect fit, true to size, super soft cotton.",
    ]
    for t in tests:
        c = classify(t)
        d = fit_direction(t)
        print(f"[{d or '-'}] {c}  ← {t}")
