"""
Phase 2 — Week 7: Brand-family fallback for below-threshold SKUs.

For a SKU with insufficient direct fit data, find same brand + same fabric type
SKUs that DO have verdicts, and synthesize a cautious fallback verdict from them.

Returns None if no comparable SKUs exist. The panel renders these with distinct
lighter styling and never shows a confidence score — just "Limited data".
"""
import json
import sqlite3
from collections import Counter

from mock_catalog import BY_SKU, CATALOG

# Cautious threshold — the fallback verdict NEVER shows a confidence score,
# so one qualifying sibling is enough to say "similar item points to X".
MIN_SIBLINGS = 1


def compute_fallback(insufficient_sku, verdicts_conn):
    """
    Look for same-brand + same-fabric siblings with ready verdicts.
    Return a fallback verdict dict or None.
    """
    src = BY_SKU.get(insufficient_sku)
    if not src:
        return None

    sibling_skus = [
        s["sku"] for s in CATALOG
        if s["sku"] != insufficient_sku
        and s["brand"] == src["brand"]
        and (s.get("fabric") or "") == (src.get("fabric") or "")
        and s["category_group"] == src["category_group"]
    ]
    if not sibling_skus:
        return None

    rows = verdicts_conn.execute(
        f"SELECT sku, fit_verdict, fit_count FROM verdicts "
        f"WHERE sku IN ({','.join('?'*len(sibling_skus))}) AND status = 'ready'",
        sibling_skus,
    ).fetchall()
    if not rows:
        return None

    verdicts_seen = [r[1] for r in rows if r[1]]
    if len(verdicts_seen) < MIN_SIBLINGS:
        return None

    counter = Counter(verdicts_seen)
    top_verdict, top_count = counter.most_common(1)[0]
    if top_count < MIN_SIBLINGS:
        return None

    return {
        "status": "fallback",
        "fit_verdict": top_verdict,
        "sibling_count": len(rows),
        "sibling_skus": [r[0] for r in rows],
        "source_description": f"Based on {len(rows)} similar {src['brand']} "
                              f"{src.get('fabric','') or ''} {src['category']} items",
        # No confidence score — fallback verdicts must never show one.
        "confidence": None,
    }


def apply_fallbacks(verdicts_db_path):
    """Update the verdicts DB in place: for each insufficient SKU, compute and
    persist a fallback verdict if one is available."""
    conn = sqlite3.connect(verdicts_db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS fallback_verdicts (
            sku TEXT PRIMARY KEY,
            fit_verdict TEXT,
            sibling_count INTEGER,
            sibling_skus_json TEXT,
            source_description TEXT
        )
    """)
    conn.execute("DELETE FROM fallback_verdicts")

    insufficient = [r[0] for r in conn.execute(
        "SELECT sku FROM verdicts WHERE status = 'insufficient'"
    ).fetchall()]

    computed = 0
    for sku in insufficient:
        fb = compute_fallback(sku, conn)
        if fb:
            conn.execute(
                "INSERT INTO fallback_verdicts VALUES (?,?,?,?,?)",
                (sku, fb["fit_verdict"], fb["sibling_count"],
                 json.dumps(fb["sibling_skus"]), fb["source_description"]),
            )
            computed += 1
            print(f"  fallback {sku:14s} -> {fb['fit_verdict']:14s} from {fb['sibling_count']} siblings")

    conn.commit()
    conn.close()
    print(f"Fallbacks computed for {computed}/{len(insufficient)} insufficient SKUs")


if __name__ == "__main__":
    import os
    HERE = os.path.dirname(os.path.abspath(__file__))
    apply_fallbacks(os.path.join(HERE, "verdicts.db"))
