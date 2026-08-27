"""
Phase 1 mock catalog — 20 SKUs across the categories the panel must handle differently.

For the case-study prototype:
- Each SKU carries `match_keywords` used by the batch pipeline to associate
  real reviews from reviews.db to the SKU (since reviews.db is app-level, not per-SKU).
- `category_group` drives panel behavior: apparel/footwear get the full fit panel,
  non_apparel gets the quality-only "Quality Check" panel (EC-2.5).
- `style_tag` = "oversized" flips the display for intentionally-loose products (EC-2.1).
"""

CATALOG = [
    # --- Apparel: fit-heavy, richest verdicts expected ---
    {"sku": "MYN-KUR-001", "title": "Anouk Women Yellow Printed Kurta",
     "category": "Kurta", "category_group": "apparel",
     "brand": "Anouk", "fabric": "Cotton", "price": 899,
     "match_keywords": ["kurta", "kurti"], "gender": "women", "myntra_ai_size_rec": "M"},
    {"sku": "MYN-KUR-002", "title": "Libas Men Blue Straight Kurta",
     "category": "Kurta", "category_group": "apparel",
     "brand": "Libas", "fabric": "Cotton Blend", "price": 1199,
     "match_keywords": ["kurta"], "gender": "men"},
    {"sku": "MYN-JNS-003", "title": "Roadster Men Slim Fit Blue Jeans",
     "category": "Jeans", "category_group": "apparel",
     "brand": "Roadster", "fabric": "Denim", "price": 1499,
     "match_keywords": ["jeans", "denim"], "gender": "men"},
    {"sku": "MYN-JNS-004", "title": "HERE&NOW Women High-Rise Skinny Jeans",
     "category": "Jeans", "category_group": "apparel",
     "brand": "HERE&NOW", "fabric": "Denim", "price": 1799,
     "match_keywords": ["jeans", "denim", "skinny"], "gender": "women"},
    {"sku": "MYN-TSH-005", "title": "HRX Men Regular Fit Cotton T-shirt",
     "category": "T-shirt", "category_group": "apparel",
     "brand": "HRX", "fabric": "Cotton", "price": 499,
     "match_keywords": ["tshirt", "t-shirt", "t shirt"], "gender": "men"},
    {"sku": "MYN-TSH-006", "title": "Roadster Oversized Boxy T-shirt",
     "category": "T-shirt", "category_group": "apparel", "style_tag": "oversized",
     "brand": "Roadster", "fabric": "Cotton", "price": 799,
     "match_keywords": ["tshirt", "t-shirt", "oversized"], "gender": "unisex"},
    {"sku": "MYN-SHT-007", "title": "Peter England Slim Fit Formal Shirt",
     "category": "Shirt", "category_group": "apparel",
     "brand": "Peter England", "fabric": "Cotton", "price": 1299,
     "match_keywords": ["shirt", "formal"], "gender": "men"},
    {"sku": "MYN-SAR-008", "title": "Mitera Pink Zari-Woven Silk Saree",
     "category": "Saree", "category_group": "apparel",
     "brand": "Mitera", "fabric": "Silk", "price": 2499,
     "match_keywords": ["saree", "sari"], "gender": "women"},
    {"sku": "MYN-DRS-009", "title": "SASSAFRAS Floral Midi Dress",
     "category": "Dress", "category_group": "apparel",
     "brand": "SASSAFRAS", "fabric": "Polyester", "price": 1399,
     "match_keywords": ["dress", "midi"], "gender": "women"},
    {"sku": "MYN-JCT-010", "title": "Roadster Men Puffer Winter Jacket",
     "category": "Jacket", "category_group": "apparel",
     "brand": "Roadster", "fabric": "Nylon", "price": 2199,
     "match_keywords": ["jacket", "puffer"], "gender": "men"},
    {"sku": "MYN-INN-011", "title": "Jockey Women Cotton Innerwear Set",
     "category": "Innerwear", "category_group": "apparel",
     "brand": "Jockey", "fabric": "Cotton", "price": 599,
     "match_keywords": ["innerwear", "bra", "panties"], "gender": "women"},

    # --- Footwear: fit still applies, richest verdicts expected ---
    {"sku": "MYN-SHO-012", "title": "Nike Air Zoom Running Shoes",
     "category": "Sneakers", "category_group": "footwear",
     "brand": "Nike", "fabric": "Mesh", "price": 5999,
     "match_keywords": ["shoes", "sneakers", "footwear"], "gender": "unisex"},
    {"sku": "MYN-SHO-013", "title": "Bata Women Block Heels",
     "category": "Heels", "category_group": "footwear",
     "brand": "Bata", "fabric": "Faux Leather", "price": 1499,
     "match_keywords": ["heels", "footwear", "shoes"], "gender": "women"},

    # --- Non-apparel: quality-only panel (EC-2.5) ---
    {"sku": "MYN-BAG-014", "title": "Baggit Women Handbag",
     "category": "Handbag", "category_group": "non_apparel",
     "brand": "Baggit", "fabric": "PU Leather", "price": 1899,
     "match_keywords": ["bag", "handbag", "purse"], "gender": "women"},
    {"sku": "MYN-WCH-015", "title": "Fastrack Analog Watch",
     "category": "Watch", "category_group": "non_apparel",
     "brand": "Fastrack", "fabric": "Steel", "price": 2499,
     "match_keywords": ["watch"], "gender": "unisex"},
    {"sku": "MYN-EAR-016", "title": "boAt Rockerz Bluetooth Earphones",
     "category": "Earphones", "category_group": "non_apparel",
     "brand": "boAt", "fabric": "Plastic", "price": 1299,
     "match_keywords": ["earphones", "headphones", "bluetooth"], "gender": "unisex"},
    {"sku": "MYN-PER-017", "title": "Fogg Deodorant Body Spray",
     "category": "Beauty", "category_group": "non_apparel",
     "brand": "Fogg", "fabric": None, "price": 249,
     "match_keywords": ["perfume", "deodorant", "spray"], "gender": "unisex"},

    # --- Sparse / new / edge-case SKUs ---
    {"sku": "MYN-KUR-018", "title": "New Launch — Anouk Chikankari Kurta (Sparse Data)",
     "category": "Kurta", "category_group": "apparel",
     "brand": "Anouk", "fabric": "Cotton", "price": 1699,
     "match_keywords": ["chikankari"], "gender": "women"},
    {"sku": "MYN-JWL-019", "title": "Voylla Oxidized Silver Anklet",
     "category": "Jewellery", "category_group": "non_apparel",
     "brand": "Voylla", "fabric": "Alloy", "price": 449,
     "match_keywords": ["anklet", "jewellery", "jewelry"], "gender": "women"},
    {"sku": "MYN-KID-020", "title": "H&M Kids Unicorn Print T-shirt",
     "category": "Kidswear", "category_group": "apparel",
     "brand": "H&M", "fabric": "Cotton", "price": 699,
     "match_keywords": ["kids", "unicorn"], "gender": "kids"},
]

BY_SKU = {s["sku"]: s for s in CATALOG}


# Phase 4 EC-6.3: mock Myntra AI Size Recommendation per SKU.
# Represents the SIZE_REC the AI says a user should order (their usual size,
# size up, or size down). We flag contradictions when this disagrees with the
# Confidence Engine's aggregated verdict.
#
# The mock is deliberate:
#   - "usual" means Myntra AI says "order your usual size"
#   - "up" means AI says "size up"
#   - "down" means AI says "size down"
# We craft a few contradictions so the demo can show EC-6.3 firing.
MYNTRA_AI_SIZE_REC = {
    "MYN-KUR-001": "usual",   # AI says usual, but reviewers say runs_small → CONTRADICTION
    "MYN-KUR-002": "up",      # AI says size up, reviewers say runs_small → agrees
    "MYN-JNS-003": "usual",   # AI says usual, reviewers say true_to_size → agrees
    "MYN-JNS-004": "usual",   # AI says usual, reviewers say fit_varies → no contradiction (varies is neutral)
    "MYN-TSH-005": "usual",   # same
    "MYN-TSH-006": "down",    # oversized: AI says size down; not contradictory
    "MYN-SHT-007": "usual",   # AI says usual, reviewers say runs_large → CONTRADICTION
    "MYN-SAR-008": "usual",   # AI says usual, reviewers say runs_large → CONTRADICTION
    "MYN-DRS-009": "usual",   # varies
    "MYN-JCT-010": "usual",   # true_to_size — agrees
    "MYN-INN-011": "usual",   # varies
    "MYN-SHO-012": "usual",   # true_to_size — agrees
    "MYN-SHO-013": "usual",   # true_to_size — agrees
    "MYN-KUR-018": "up",      # AI says size up, brand fallback runs_small → agrees
}


def ai_rec_contradiction(sku_id, fit_verdict):
    """Return True if Myntra AI Size Rec disagrees with the Confidence verdict."""
    ai = MYNTRA_AI_SIZE_REC.get(sku_id)
    if not ai or not fit_verdict:
        return False
    # Contradiction rules:
    #  AI says "usual" but verdict says runs_small (AI should have said "up")
    #  AI says "usual" but verdict says runs_large (AI should have said "down")
    #  AI says "up" but verdict says runs_large  (AI is wrong direction)
    #  AI says "down" but verdict says runs_small (AI is wrong direction)
    contradictions = {
        ("usual", "runs_small"), ("usual", "runs_large"),
        ("up", "runs_large"), ("down", "runs_small"),
    }
    return (ai, fit_verdict) in contradictions


def ai_rec_display(sku_id):
    ai = MYNTRA_AI_SIZE_REC.get(sku_id)
    return {"usual": "Order your usual size", "up": "Size up", "down": "Size down"}.get(ai)


def get(sku):
    return BY_SKU.get(sku)


def all_skus():
    return list(BY_SKU.keys())


def by_group(group):
    return [s for s in CATALOG if s["category_group"] == group]
