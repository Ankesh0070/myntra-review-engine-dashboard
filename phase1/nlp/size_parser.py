"""
Phase 2 — Week 7: Per-size fit direction extraction.

Pulls per-size signals from a review sentence:
  "L fits true but M runs tight"      → {"L": "true", "M": "small"}
  "ordered XL, fits perfect"          → {"XL": "true"}
  "size M is too tight in the chest"  → {"M": "small"}

Feeds the size-personalized verdict — when a user's Fit Profile carries their
usual_size, the panel highlights the direction for that size specifically.
"""
import re
from .aspect_classifier import fit_direction

SIZE_TOKEN = r"(XXS|XS|S|M|L|XL|XXL|XXXL|\d{2})"
SIZE_MENTION = re.compile(
    r"\b(?:size\s+)?" + SIZE_TOKEN + r"\b(?:\s+(?:fits?|runs?|is|was|feels?|felt))?",
    re.I,
)


def extract_size_directions(sentence):
    """
    Return {SIZE: direction} for each size mentioned in the sentence
    where the direction was recoverable. Direction ∈ {small, large, true}.
    """
    if not sentence:
        return {}
    # Split into short clauses on commas / "but" / "and" so per-size direction
    # doesn't bleed across sizes in the same sentence.
    clauses = re.split(r",|\bbut\b|\band\b|;", sentence, flags=re.I)
    out = {}
    for clause in clauses:
        sizes = [m.group(1).upper() for m in SIZE_MENTION.finditer(clause)]
        # Only apply if this clause names exactly one size — otherwise the
        # direction is ambiguous and we skip.
        if len(sizes) != 1:
            continue
        d = fit_direction(clause)
        if d:
            out[sizes[0]] = d
    return out


if __name__ == "__main__":
    tests = [
        "L fits true but M runs tight",
        "Ordered size XL and it fits perfect, true to size",
        "Size M is too tight in the chest",
        "Bhai maine L order kiya, bahut dhila hai",
        "S is too small, L is fine",  # ambiguous — both sizes named separately
        "Just a regular kurta, nothing special",
    ]
    for t in tests:
        print(f"{extract_size_directions(t)}  ← {t}")
