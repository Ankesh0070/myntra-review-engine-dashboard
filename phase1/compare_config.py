"""
Phase 3 — Week 9 D1-D2: Comparison group definitions.

Data-driven, not hardcoded — the plan (Wk9 D1-D2) explicitly calls this out.
Each group defines which product categories are comparable together, and any
sub-category incompatibilities to exclude (EC-4.3).

To add a new group in production, add a row here and redeploy. No code change.
"""

COMPARISON_GROUPS = [
    {
        "id": "kurta_family",
        "label": "Kurtas",
        "categories": ["Kurta"],
        "gender_split": True,      # men's kurtas don't compare against women's (EC-4.3)
    },
    {
        "id": "jeans_family",
        "label": "Jeans",
        "categories": ["Jeans"],
        "gender_split": True,
    },
    {
        "id": "tshirt_family",
        "label": "T-shirts",
        "categories": ["T-shirt"],
        # Deliberately no gender_split — unisex tees compare against gendered
        "gender_split": False,
    },
    {
        "id": "shirt_family",
        "label": "Shirts",
        "categories": ["Shirt"],
        "gender_split": True,
    },
    {
        "id": "dress_family",
        "label": "Dresses",
        "categories": ["Dress", "Saree"],
        "gender_split": False,     # both women-only categories
    },
    {
        "id": "footwear_family",
        "label": "Footwear",
        "categories": ["Sneakers", "Heels"],
        "gender_split": True,      # different form factors — sub-category mismatch (EC-4.3)
        # Explicit incompatible pairs even inside the same group
        "incompatible_pairs": [("Sneakers", "Heels")],
    },
    {
        "id": "outerwear_family",
        "label": "Jackets",
        "categories": ["Jacket"],
        "gender_split": True,
    },
]


def group_for_sku(sku_dict):
    """Return the comparison group a SKU belongs to, or None."""
    for g in COMPARISON_GROUPS:
        if sku_dict["category"] in g["categories"]:
            return g
    return None


def can_compare(sku_a, sku_b):
    """Two SKUs can be compared if they share a group, pass gender-split rules,
    and are not in an incompatible sub-category pair."""
    g = group_for_sku(sku_a)
    if not g or group_for_sku(sku_b) is not g:
        return False
    if g.get("gender_split") and sku_a["gender"] != sku_b["gender"]:
        # Unisex flex — unisex compares against either
        if sku_a["gender"] != "unisex" and sku_b["gender"] != "unisex":
            return False
    for a, b in g.get("incompatible_pairs", []):
        cats = {sku_a["category"], sku_b["category"]}
        if cats == {a, b}:
            return False
    return True
