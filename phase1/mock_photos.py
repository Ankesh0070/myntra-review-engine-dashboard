"""
Phase 2 — Week 6: Mock review-photo generator with body-type tags.

reviews.db has no real photos, so we generate SVG placeholder "review photos"
per SKU, each tagged with body-type metadata (height range, build, size worn)
and a photo_type classification. The filtering/ordering logic in the API is
real — only the pixels are placeholders.

Every photo carries:
  - photo_id, sku
  - photo_type: product_worn | product_flat | packaging | other  (EC-3.4)
  - height_cm, build, size            (nullable per EC-3.2)
  - svg_data_uri                      (base64 data: URI, renders anywhere)
  - reviewer_name                     (anonymized, first-name only)
"""
import base64
import hashlib
import random

from mock_catalog import CATALOG

# Body-type distribution for the mock photo set. Roughly matches the survey
# distribution — slight bias to medium builds, all height buckets present,
# a few rare-body-type photos so EC-3.3 can be exercised.
BODY_TYPES = [
    {"height_cm": 152, "build": "slim",   "size": "S",   "weight": 1.0},
    {"height_cm": 157, "build": "slim",   "size": "S",   "weight": 1.5},
    {"height_cm": 160, "build": "medium", "size": "M",   "weight": 2.5},
    {"height_cm": 163, "build": "medium", "size": "M",   "weight": 3.0},
    {"height_cm": 168, "build": "medium", "size": "L",   "weight": 2.0},
    {"height_cm": 170, "build": "broad",  "size": "L",   "weight": 1.5},
    {"height_cm": 175, "build": "broad",  "size": "XL",  "weight": 1.5},
    {"height_cm": 180, "build": "broad",  "size": "XL",  "weight": 1.0},
    {"height_cm": 185, "build": "broad",  "size": "XXL", "weight": 0.4},  # rare — EC-3.3
    {"height_cm": None, "build": None,    "size": None,  "weight": 1.5},  # no-signal — EC-3.2
]

PHOTO_TYPES = [
    ("product_worn",   0.55),
    ("product_flat",   0.20),
    ("packaging",      0.15),
    ("other",          0.10),
]

REVIEWER_NAMES = [
    "Priya", "Ankit", "Sneha", "Rohan", "Divya", "Arjun", "Kavya", "Vikram",
    "Neha", "Raj", "Meera", "Aditya", "Pooja", "Karan", "Ishita", "Sameer",
    "Riya", "Manish", "Ananya", "Tarun", "Shreya", "Nikhil", "Anjali", "Rahul",
]

CATEGORY_PALETTE = {
    "Kurta":     ("#f4c869", "#c98a2b"),
    "Jeans":     ("#4a68a3", "#2d3f6b"),
    "T-shirt":   ("#e8e8ea", "#6a6e73"),
    "Shirt":     ("#c9d8ee", "#4a68a3"),
    "Saree":     ("#e88bb6", "#a5406f"),
    "Dress":     ("#f2b6c6", "#c26a86"),
    "Jacket":    ("#3d4a5c", "#1e2632"),
    "Innerwear": ("#f5e0d3", "#a67c65"),
    "Sneakers":  ("#e8e8ea", "#2d3f6b"),
    "Heels":     ("#8b1e3f", "#4a0f22"),
    "Handbag":   ("#c8a878", "#8b6f4d"),
    "Watch":     ("#2d2d33", "#a7a7ad"),
    "Earphones": ("#1a1a1e", "#5a5a63"),
    "Beauty":    ("#eae0f5", "#8770b0"),
    "Jewellery": ("#d4b56a", "#8b6f2d"),
    "Kidswear":  ("#c9e8f2", "#5c8ea6"),
}


def _rng(sku):
    """Deterministic RNG so photos are stable across runs."""
    seed = int(hashlib.sha1(sku.encode()).hexdigest()[:8], 16)
    return random.Random(seed)


def _weighted_choice(rng, options):
    total = sum(w for _, w in options)
    r = rng.uniform(0, total)
    cum = 0
    for label, w in options:
        cum += w
        if r <= cum:
            return label
    return options[-1][0]


def _weighted_body(rng):
    total = sum(b["weight"] for b in BODY_TYPES)
    r = rng.uniform(0, total)
    cum = 0
    for b in BODY_TYPES:
        cum += b["weight"]
        if r <= cum:
            return b
    return BODY_TYPES[-1]


def _svg_photo(sku_title, category, body, photo_type, reviewer):
    """Small SVG that reads clearly as a placeholder — not a real product photo."""
    fg, bg = CATEGORY_PALETTE.get(category, ("#e0e0e5", "#5a5c60"))
    if photo_type == "packaging":
        fg, bg = "#c9b28a", "#7a6547"
    elif photo_type == "other":
        fg, bg = "#d5d7db", "#7a7d82"
    label_lines = [reviewer]
    if body["height_cm"]:
        ft = int(body["height_cm"] / 30.48)
        inch = round((body["height_cm"] / 30.48 - ft) * 12)
        label_lines.append(f"{ft}'{inch}\" · {body['build']} · size {body['size']}")
    else:
        label_lines.append("(no body-type shared)")
    label_lines.append(photo_type.replace("_", " "))
    tspans = "".join(
        f'<tspan x="90" dy="{18 if i else 0}">{line}</tspan>'
        for i, line in enumerate(label_lines)
    )
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="180" height="220" viewBox="0 0 180 220">
      <rect width="180" height="220" fill="{fg}" rx="10"/>
      <rect x="10" y="10" width="160" height="140" fill="{bg}" rx="6" opacity="0.7"/>
      <text x="90" y="80" text-anchor="middle" fill="#fff" font-family="sans-serif" font-size="11" opacity="0.65">mock review photo</text>
      <text x="90" y="170" text-anchor="middle" fill="#1a1a1e" font-family="sans-serif" font-size="10" font-weight="600">{tspans}</text>
    </svg>"""
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return "data:image/svg+xml;base64," + b64


def photos_for_sku(sku, count_range=(6, 14)):
    """Return list of photo dicts for one SKU, deterministic per SKU."""
    rng = _rng(sku["sku"])
    n = rng.randint(*count_range)
    photos = []
    for i in range(n):
        body = _weighted_body(rng)
        ptype = _weighted_choice(rng, PHOTO_TYPES)
        reviewer = rng.choice(REVIEWER_NAMES)
        photos.append({
            "photo_id": f"{sku['sku']}-P{i+1:02d}",
            "sku": sku["sku"],
            "photo_type": ptype,
            "height_cm": body["height_cm"],
            "build": body["build"],
            "size": body["size"],
            "reviewer_name": reviewer,
            "svg_data_uri": _svg_photo(sku["title"], sku["category"], body, ptype, reviewer),
        })
    return photos


def generate_all():
    """Photos for the entire catalog. Called by batch_pipeline."""
    all_photos = []
    for sku in CATALOG:
        # A couple of SKUs deliberately get very few or zero product_worn photos
        # so the "no photos" fallback (EC-3.1) can be exercised.
        if sku["sku"] == "MYN-KUR-018":  # sparse new launch — no photos yet
            continue
        if sku["sku"] == "MYN-EAR-016":  # earphones — no worn photos ever
            photos = photos_for_sku(sku, count_range=(3, 5))
            for p in photos:
                p["photo_type"] = "product_flat" if p["photo_type"] == "product_worn" else p["photo_type"]
            all_photos.extend(photos)
            continue
        all_photos.extend(photos_for_sku(sku))
    return all_photos


if __name__ == "__main__":
    photos = generate_all()
    print(f"Generated {len(photos)} photos across {len(CATALOG)} SKUs")
    # Print a per-SKU histogram of photo types
    from collections import Counter, defaultdict
    per_sku = defaultdict(Counter)
    for p in photos:
        per_sku[p["sku"]][p["photo_type"]] += 1
    for sku, counts in sorted(per_sku.items()):
        print(f"  {sku:14s} {dict(counts)}")
