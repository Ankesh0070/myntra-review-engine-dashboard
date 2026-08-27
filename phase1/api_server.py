"""
Confidence Engine API.

Phase 1 endpoints:
  GET  /confidence/api/catalog
  GET  /confidence/api/product/{sku}
  GET  /confidence/api/confidence/{sku}           (add ?user_id=… for Phase 2 personalization)
  POST /confidence/api/helpfulness
  GET  /confidence/api/health

Phase 2 additions:
  GET  /confidence/api/profile?user_id=…          — read Fit Profile
  PUT  /confidence/api/profile                    — {user_id, height_cm, build, usual_size}
  DELETE /confidence/api/profile?user_id=…        — permanent delete (EC-5.5)
  POST /confidence/api/profile/dismiss            — {user_id} — increments prompt dismiss counter
"""
import http.server
import json
import os
import socketserver
import sqlite3
import time
import uuid
from urllib.parse import urlparse, parse_qs

from mock_catalog import CATALOG, BY_SKU, ai_rec_contradiction, ai_rec_display, MYNTRA_AI_SIZE_REC
from compare_config import COMPARISON_GROUPS, group_for_sku, can_compare

HERE = os.path.dirname(os.path.abspath(__file__))
VERDICTS_DB = os.path.join(HERE, "verdicts.db")
STATIC_DIR = HERE

MAX_PROMPT_DISMISS = 3          # after this many dismissals, stop prompting (EC-5.2)
RARE_BODY_WIDEN_CM = 8          # widening radius for rare body types (EC-3.3)
MAX_WISHLIST_SCAN = 200         # scan cap for very large wishlists (EC-8.3)
MAX_COMPARE_ITEMS = 4           # max items in one comparison matrix


def _ensure_wishlist_table():
    """Defensive migration if api_server was run before batch_pipeline."""
    conn = _db()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS wishlist (
                user_id TEXT, sku TEXT, added_at REAL,
                PRIMARY KEY (user_id, sku)
            );
            CREATE INDEX IF NOT EXISTS idx_wishlist_user ON wishlist(user_id, added_at DESC);
        """)
        conn.commit()
    finally:
        conn.close()

FALLBACK_COPY = {
    "no_fit_mentions": {
        "headline": "No fit feedback yet",
        "body": "We haven't found reviews discussing fit for this item. Consider checking the size chart or ordering your usual size with easy exchange.",
    },
    "insufficient_data": {
        "headline": "Limited fit data",
        "body": "Only a few reviewers have discussed fit for this item so far. What's available is shown below, but treat with caution.",
    },
    "no_reviews": {
        "headline": "New arrival",
        "body": "This product is new — no customer reviews yet. Size chart and easy exchange are your best bets.",
    },
}


def _db():
    conn = sqlite3.connect(VERDICTS_DB)
    conn.row_factory = sqlite3.Row
    return conn


# -------------------- Profile CRUD --------------------

def _get_profile(user_id):
    conn = _db()
    try:
        row = conn.execute("SELECT * FROM user_profiles WHERE user_id = ?", (user_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def _put_profile(payload):
    user_id = payload.get("user_id")
    if not user_id:
        return 400, {"error": "user_id_required"}
    height = payload.get("height_cm")
    build = payload.get("build")
    size = payload.get("usual_size")
    # Deliberately no validation on conflicting inputs (EC-5.4) — a person who
    # says they're slim + XXL knows their body better than our rules.
    if build and build not in ("slim", "medium", "broad"):
        return 400, {"error": "invalid_build"}
    now = time.time()
    conn = _db()
    try:
        existing = conn.execute("SELECT user_id FROM user_profiles WHERE user_id = ?", (user_id,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE user_profiles SET height_cm=?, build=?, usual_size=?, updated_at=? WHERE user_id=?",
                (height, build, size, now, user_id),
            )
        else:
            conn.execute(
                "INSERT INTO user_profiles (user_id, height_cm, build, usual_size, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?)",
                (user_id, height, build, size, now, now),
            )
        conn.commit()
    finally:
        conn.close()
    return 200, {"ok": True, "profile": _get_profile(user_id)}


def _delete_profile(user_id):
    if not user_id:
        return 400, {"error": "user_id_required"}
    conn = _db()
    try:
        conn.execute("DELETE FROM user_profiles WHERE user_id = ?", (user_id,))
        conn.commit()
    finally:
        conn.close()
    return 200, {"ok": True, "deleted": user_id}


def _dismiss_prompt(user_id):
    if not user_id:
        return 400, {"error": "user_id_required"}
    now = time.time()
    conn = _db()
    try:
        existing = conn.execute("SELECT user_id, prompt_dismiss_count FROM user_profiles WHERE user_id = ?", (user_id,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE user_profiles SET prompt_dismiss_count = prompt_dismiss_count + 1, updated_at=? WHERE user_id=?",
                (now, user_id),
            )
        else:
            conn.execute(
                "INSERT INTO user_profiles (user_id, prompt_dismiss_count, created_at, updated_at) VALUES (?,1,?,?)",
                (user_id, now, now),
            )
        conn.commit()
        row = conn.execute("SELECT prompt_dismiss_count FROM user_profiles WHERE user_id = ?", (user_id,)).fetchone()
    finally:
        conn.close()
    return 200, {"ok": True, "dismiss_count": row["prompt_dismiss_count"]}


# -------------------- Photos --------------------

def _photos_for_sku(sku_id, profile):
    """Return photos for the SKU, sorted by body-type match if profile provided.
    Non-worn photo types filtered out (EC-3.4)."""
    conn = _db()
    try:
        rows = conn.execute(
            "SELECT photo_id, sku, photo_type, height_cm, build, size, reviewer_name, svg_data_uri "
            "FROM sku_photos WHERE sku = ? AND photo_type IN ('product_worn','product_flat')",
            (sku_id,),
        ).fetchall()
    finally:
        conn.close()
    photos = [dict(r) for r in rows]
    if not photos:
        return {"photos": [], "matched_count": 0, "match_mode": "none"}

    if not profile or not any([profile.get("height_cm"), profile.get("build"), profile.get("usual_size")]):
        return {"photos": photos, "matched_count": 0, "match_mode": "no_profile"}

    # Score each photo by body-type similarity to the user's profile.
    scored = []
    for p in photos:
        score = _match_score(profile, p)
        scored.append((score, p))
    scored.sort(key=lambda x: -x[0])
    matched = sum(1 for s, _ in scored if s >= 2)
    if matched == 0:
        # Widen the radius for rare body types (EC-3.3, EC-5.1)
        widened = [p for s, p in scored if s >= 1]
        return {
            "photos": widened + [p for s, p in scored if s < 1],
            "matched_count": len(widened),
            "match_mode": "widened",
        }
    return {
        "photos": [p for _, p in scored],
        "matched_count": matched,
        "match_mode": "matched",
    }


def _match_score(profile, photo):
    score = 0
    if profile.get("build") and photo.get("build") == profile["build"]:
        score += 2
    if profile.get("usual_size") and photo.get("size") == profile["usual_size"]:
        score += 2
    if profile.get("height_cm") and photo.get("height_cm"):
        diff = abs(profile["height_cm"] - photo["height_cm"])
        if diff <= 5:
            score += 2
        elif diff <= RARE_BODY_WIDEN_CM:
            score += 1
    return score


# -------------------- Verdict response --------------------

def _confidence_response(sku_id, user_id=None):
    product = BY_SKU.get(sku_id)
    if not product:
        return 404, {"error": "sku_not_found", "sku": sku_id}

    profile = _get_profile(user_id) if user_id else None
    show_profile_prompt = _should_show_prompt(profile)

    conn = _db()
    try:
        row = conn.execute("SELECT * FROM verdicts WHERE sku = ?", (sku_id,)).fetchone()
        fb_row = conn.execute("SELECT * FROM fallback_verdicts WHERE sku = ?", (sku_id,)).fetchone()
    finally:
        conn.close()

    cache_age_sec = int(time.time() - row["computed_at"]) if row else None
    stale = cache_age_sec is not None and cache_age_sec > 86400

    panel_mode = "quality_only" if product["category_group"] == "non_apparel" else "full"

    style_note = None
    if product.get("style_tag") == "oversized":
        style_note = "This product is intentionally oversized by design."

    photos_payload = _photos_for_sku(sku_id, profile) if panel_mode == "full" else {"photos": [], "matched_count": 0, "match_mode": "n/a"}

    base = {
        "sku": sku_id,
        "product": {
            "title": product["title"],
            "brand": product["brand"],
            "category": product["category"],
            "category_group": product["category_group"],
            "gender": product["gender"],
            "fabric": product.get("fabric"),
            "price": product["price"],
        },
        "panel_mode": panel_mode,
        "style_note": style_note,
        "cache_age_seconds": cache_age_sec,
        "stale": stale,
        "profile": profile,
        "show_profile_prompt": show_profile_prompt,
        "photos": photos_payload["photos"],
        "photo_match_count": photos_payload["matched_count"],
        "photo_match_mode": photos_payload["match_mode"],
    }

    if row is None or row["status"] != "ready":
        reason = row["fallback_reason"] if row else "no_reviews"
        base.update({
            "status": "insufficient",
            "fallback_reason": reason,
            "fallback_copy": FALLBACK_COPY.get(reason, FALLBACK_COPY["no_reviews"]),
            "fit_count": row["fit_count"] if row else 0,
            "fit_verdict": None,
            "confidence": None,
            "aspects": [],
            "sample_quotes": [],
            "body_signal_count": 0,
            "size_highlight": None,
        })
        # Attach brand-family fallback if available
        if fb_row:
            base["brand_fallback"] = {
                "fit_verdict": fb_row["fit_verdict"],
                "sibling_count": fb_row["sibling_count"],
                "source_description": fb_row["source_description"],
            }
        return 200, base

    aspects = json.loads(row["aspects_json"] or "[]")
    if panel_mode == "quality_only":
        aspects = [a for a in aspects if a["aspect"] != "fit_accuracy"]

    per_size = json.loads(row["per_size_json"] or "{}")
    size_highlight = None
    if profile and profile.get("usual_size") and profile["usual_size"] in per_size:
        info = per_size[profile["usual_size"]]
        size_highlight = {
            "size": profile["usual_size"],
            "direction": info["direction"],
            "mention_count": info["mention_count"],
        }

    body_split = None
    try:
        body_split = json.loads(row["body_split_json"]) if row["body_split_json"] else None
    except (KeyError, IndexError):
        body_split = None

    ai_flag = False
    ai_display = None
    if panel_mode == "full" and row["fit_verdict"]:
        ai_flag = ai_rec_contradiction(sku_id, row["fit_verdict"])
        ai_display = ai_rec_display(sku_id)

    base.update({
        "status": "ready",
        "fallback_reason": None,
        "fit_count": row["fit_count"],
        "fit_verdict": row["fit_verdict"] if panel_mode == "full" else None,
        "confidence": row["confidence"],
        "aspects": aspects,
        "sample_quotes": json.loads(row["sample_quotes_json"] or "[]"),
        "body_signal_count": row["body_signal_count"],
        "direction_breakdown": json.loads(row["direction_json"] or "{}"),
        "per_size": per_size,
        "size_highlight": size_highlight,
        "body_split": body_split,
        "ai_size_rec": ai_display,
        "ai_contradiction": ai_flag,
    })
    return 200, base


def _should_show_prompt(profile):
    """EC-5.2: stop prompting after MAX_PROMPT_DISMISS dismissals."""
    if not profile:
        return True
    has_data = any([profile.get("height_cm"), profile.get("build"), profile.get("usual_size")])
    if has_data:
        return False
    return (profile.get("prompt_dismiss_count") or 0) < MAX_PROMPT_DISMISS


# -------------------- Catalog / Health --------------------

def _catalog_response():
    conn = _db()
    try:
        verdict_status = {r["sku"]: r["status"] for r in conn.execute("SELECT sku, status FROM verdicts")}
    finally:
        conn.close()
    items = []
    for s in CATALOG:
        items.append({
            "sku": s["sku"],
            "title": s["title"],
            "brand": s["brand"],
            "category": s["category"],
            "category_group": s["category_group"],
            "price": s["price"],
            "verdict_status": verdict_status.get(s["sku"], "no_verdict"),
        })
    return 200, {"items": items, "count": len(items)}


def _health_response():
    conn = _db()
    try:
        cov = conn.execute("SELECT status, COUNT(*) c FROM verdicts GROUP BY status").fetchall()
        last_run = conn.execute(
            "SELECT * FROM pipeline_runs ORDER BY run_id DESC LIMIT 1"
        ).fetchone()
        votes = conn.execute(
            "SELECT SUM(CASE WHEN vote>0 THEN 1 ELSE 0 END) up, "
            "SUM(CASE WHEN vote<0 THEN 1 ELSE 0 END) down FROM helpfulness"
        ).fetchone()
        profiles = conn.execute("SELECT COUNT(*) c FROM user_profiles WHERE height_cm IS NOT NULL OR build IS NOT NULL OR usual_size IS NOT NULL").fetchone()
        photos = conn.execute("SELECT COUNT(*) c FROM sku_photos").fetchone()
        fallbacks = conn.execute("SELECT COUNT(*) c FROM fallback_verdicts").fetchone()
    finally:
        conn.close()
    return 200, {
        "coverage": {row["status"]: row["c"] for row in cov},
        "last_batch_run": dict(last_run) if last_run else None,
        "helpfulness": {"up": (votes["up"] or 0), "down": (votes["down"] or 0)},
        "profiles_created": profiles["c"],
        "photos_indexed": photos["c"],
        "fallback_verdicts": fallbacks["c"],
    }


def _record_helpfulness(payload):
    sku = payload.get("sku")
    user_id = payload.get("user_id") or str(uuid.uuid4())
    vote = int(payload.get("vote", 0))
    if sku not in BY_SKU or vote not in (-1, 1):
        return 400, {"error": "invalid_payload"}
    conn = _db()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO helpfulness (sku, user_id, vote, created_at) VALUES (?,?,?,?)",
            (sku, user_id, vote, time.time()),
        )
        conn.commit()
    finally:
        conn.close()
    return 200, {"ok": True, "user_id": user_id}


# -------------------- Wishlist --------------------

def _wishlist_get(user_id):
    """Recent 200 wishlisted items for a user (EC-8.3 scan cap)."""
    conn = _db()
    try:
        rows = conn.execute(
            "SELECT sku, added_at FROM wishlist WHERE user_id = ? "
            "ORDER BY added_at DESC LIMIT ?",
            (user_id, MAX_WISHLIST_SCAN),
        ).fetchall()
    finally:
        conn.close()
    items = []
    for r in rows:
        sku = BY_SKU.get(r["sku"])
        if not sku:
            continue
        items.append({
            "sku": r["sku"],
            "title": sku["title"],
            "brand": sku["brand"],
            "category": sku["category"],
            "category_group": sku["category_group"],
            "gender": sku["gender"],
            "price": sku["price"],
            "added_at": r["added_at"],
        })
    return items


def _wishlist_add(user_id, sku):
    if not user_id or sku not in BY_SKU:
        return 400, {"error": "invalid_payload"}
    conn = _db()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO wishlist (user_id, sku, added_at) VALUES (?,?,?)",
            (user_id, sku, time.time()),
        )
        conn.commit()
    finally:
        conn.close()
    return 200, {"ok": True, "wishlist": _wishlist_get(user_id)}


def _wishlist_remove(user_id, sku):
    if not user_id or not sku:
        return 400, {"error": "invalid_payload"}
    conn = _db()
    try:
        conn.execute("DELETE FROM wishlist WHERE user_id = ? AND sku = ?", (user_id, sku))
        conn.commit()
    finally:
        conn.close()
    return 200, {"ok": True, "wishlist": _wishlist_get(user_id)}


# -------------------- Compare suggestions + matrix --------------------

def _compare_suggestions(user_id):
    """
    Group user's wishlist by comparison group. Return groups with 2+ items
    (EC-4.1: single-item groups are excluded), top 3 by item count.
    """
    items = _wishlist_get(user_id)
    grouped = {}
    for it in items:
        g = group_for_sku(BY_SKU[it["sku"]])
        if not g:
            continue
        key = g["id"]
        # If gender_split, split by gender within the group so men's + women's
        # kurtas don't get suggested together (EC-4.3).
        if g.get("gender_split") and it["gender"] != "unisex":
            key = f'{g["id"]}::{it["gender"]}'
        grouped.setdefault(key, {
            "group_id": g["id"],
            "label": g["label"],
            "gender": it["gender"] if g.get("gender_split") else None,
            "items": [],
        })["items"].append(it)

    suggestions = []
    for key, entry in grouped.items():
        if len(entry["items"]) < 2:
            continue
        entry["count"] = len(entry["items"])
        entry["display_label"] = (
            f'{entry["count"]} {entry["label"]}'
            + (f" ({entry['gender']})" if entry.get("gender") else "")
        )
        suggestions.append(entry)

    suggestions.sort(key=lambda s: -s["count"])
    return {
        "wishlist_total": len(items),
        "wishlist_scanned": len(items),
        "suggestions": suggestions[:3],
    }


def _compare_matrix(sku_ids, user_id=None):
    """
    Build the comparison matrix for up to MAX_COMPARE_ITEMS SKUs.
    Fit verdict comes from the cache (Phase 1); price/stock is 'live' (Phase 3
    plan calls out that live data goes here — for the prototype we simulate).
    """
    if len(sku_ids) < 2:
        return 400, {"error": "need_at_least_two_skus"}
    if len(sku_ids) > MAX_COMPARE_ITEMS:
        sku_ids = sku_ids[:MAX_COMPARE_ITEMS]

    products = [BY_SKU.get(s) for s in sku_ids]
    if any(p is None for p in products):
        return 400, {"error": "sku_not_found"}

    # EC-4.3: sub-category mismatch check
    for i in range(len(products)):
        for j in range(i + 1, len(products)):
            if not can_compare(products[i], products[j]):
                return 400, {
                    "error": "incompatible_items",
                    "detail": f"{products[i]['sku']} and {products[j]['sku']} are not in the same comparison group.",
                }

    profile = _get_profile(user_id) if user_id else None

    conn = _db()
    try:
        verdict_rows = {
            r["sku"]: dict(r) for r in conn.execute(
                f"SELECT * FROM verdicts WHERE sku IN ({','.join('?'*len(sku_ids))})",
                sku_ids,
            ).fetchall()
        }
        fb_rows = {
            r["sku"]: dict(r) for r in conn.execute(
                f"SELECT * FROM fallback_verdicts WHERE sku IN ({','.join('?'*len(sku_ids))})",
                sku_ids,
            ).fetchall()
        }
    finally:
        conn.close()

    columns = []
    for p in products:
        v = verdict_rows.get(p["sku"])
        fb = fb_rows.get(p["sku"])
        stock = _simulate_stock(p, profile)
        col = {
            "sku": p["sku"],
            "title": p["title"],
            "brand": p["brand"],
            "category": p["category"],
            "gender": p["gender"],
            "fabric": p.get("fabric"),
            "price": p["price"],
            "in_stock_user_size": stock["in_stock"],
            "stock_note": stock["note"],
            "return_window_days": _simulate_return_window(p),
            "fit_verdict": v["fit_verdict"] if v and v["status"] == "ready" else None,
            "fit_verdict_source": "primary",
            "fit_confidence": v["confidence"] if v and v["status"] == "ready" else None,
            "fit_count": v["fit_count"] if v else 0,
            "top_quote": None,
            "size_highlight": None,
            "size_personalized": False,
            "recency_flag": _recency_flag(v) if v else None,
        }
        if v and v["status"] == "ready":
            quotes = json.loads(v["sample_quotes_json"] or "[]")
            col["top_quote"] = quotes[0] if quotes else None
            per_size = json.loads(v["per_size_json"] or "{}")
            if profile and profile.get("usual_size") and profile["usual_size"] in per_size:
                info = per_size[profile["usual_size"]]
                col["size_highlight"] = {
                    "size": profile["usual_size"],
                    "direction": info["direction"],
                    "mention_count": info["mention_count"],
                }
                col["size_personalized"] = True
        elif fb:
            col["fit_verdict"] = fb["fit_verdict"]
            col["fit_verdict_source"] = "brand_fallback"
            col["fit_confidence"] = None
        columns.append(col)

    # Dimension list controls the UI's row order
    dimensions = [
        {"key": "price", "label": "Price"},
        {"key": "fit_verdict", "label": "Fit"},
        {"key": "fabric", "label": "Fabric"},
        {"key": "fit_count", "label": "Reviews on fit"},
        {"key": "in_stock_user_size", "label": "In stock (your size)"},
        {"key": "return_window_days", "label": "Return window"},
        {"key": "top_quote", "label": "Top review"},
    ]

    return 200, {
        "columns": columns,
        "dimensions": dimensions,
        "user_profile": profile,
        "generated_at": time.time(),
    }


def _simulate_stock(product, profile):
    """
    Stock is 'live' in production; simulated deterministically here so the
    prototype demonstrates the out-of-stock cell state (EC-4.4).
    """
    key = product["sku"] + (profile.get("usual_size", "") if profile else "")
    h = int(hashlib.sha1(key.encode()).hexdigest()[:4], 16)
    in_stock = (h % 5) != 0   # ~20% out of stock, deterministic per sku+size
    size = (profile or {}).get("usual_size") or "M"
    return {
        "in_stock": in_stock,
        "note": f"Size {size} " + ("in stock" if in_stock else "out of stock"),
    }


def _simulate_return_window(product):
    """Same brand → same policy in production; simulated here."""
    if product["category_group"] == "non_apparel":
        return 10
    if product.get("style_tag") == "oversized":
        return 14
    return 30


def _recency_flag(verdict_row):
    """
    EC-2.2: if recent reviews trend differently. In this prototype we don't
    have review timestamps at the SKU level — we return None. In production,
    the batch pipeline would emit a `recency_shift` field on the verdict row.
    """
    return None


import hashlib


# -------------------- Phase 4: analytics + alerts --------------------

# Guardrail thresholds — Wk15 D3-D4 in ImplementationPlan.
ALERT_THRESHOLDS = {
    "helpfulness_positive_min": 0.60,   # <60% positive helpfulness fires warning
    "coverage_min": 0.70,               # <70% SKU coverage fires warning
    "stale_cache_hours": 24,            # any verdict >24h old fires warning
    "ai_contradiction_max": 0.30,       # >30% of ready SKUs contradicting AI fires warning
    "insufficient_batch_hours": 26,     # batch job hasn't run in 26h fires critical
}


def _analytics_response():
    """
    Everything the Phase 4 dashboard needs. Real numbers where we have them
    (helpfulness votes, coverage, contradictions), simulated where we don't
    (A/B outcome — clearly labeled as prototype-only).
    """
    conn = _db()
    try:
        # Coverage by category_group
        cov_rows = conn.execute("SELECT sku, status, fit_verdict FROM verdicts").fetchall()
        by_group = {}
        by_verdict = Counter()
        for r in cov_rows:
            sku = BY_SKU.get(r["sku"])
            if not sku:
                continue
            g = sku["category_group"]
            entry = by_group.setdefault(g, {"total": 0, "ready": 0, "insufficient": 0})
            entry["total"] += 1
            entry["ready" if r["status"] == "ready" else "insufficient"] += 1
            if r["status"] == "ready" and r["fit_verdict"]:
                by_verdict[r["fit_verdict"]] += 1

        # Helpfulness rollup per SKU + per verdict type
        vote_rows = conn.execute("SELECT sku, vote FROM helpfulness").fetchall()
        per_sku_votes = {}
        for v in vote_rows:
            e = per_sku_votes.setdefault(v["sku"], {"up": 0, "down": 0})
            e["up" if v["vote"] > 0 else "down"] += 1
        per_sku_helpfulness = []
        for sku, c in per_sku_votes.items():
            total = c["up"] + c["down"]
            if total == 0:
                continue
            per_sku_helpfulness.append({
                "sku": sku,
                "title": BY_SKU.get(sku, {}).get("title", sku),
                "up": c["up"], "down": c["down"],
                "positive_rate": round(100 * c["up"] / total),
            })
        per_sku_helpfulness.sort(key=lambda x: x["positive_rate"])
        total_votes = sum(v["up"] + v["down"] for v in per_sku_votes.values())
        total_up = sum(v["up"] for v in per_sku_votes.values())
        overall_helpfulness = round(100 * total_up / total_votes) if total_votes else None

        # AI contradiction rate
        ai_contra = 0
        ready_with_verdict = 0
        for r in cov_rows:
            if r["status"] == "ready" and r["fit_verdict"]:
                ready_with_verdict += 1
                if ai_rec_contradiction(r["sku"], r["fit_verdict"]):
                    ai_contra += 1
        ai_contradiction_rate = round(100 * ai_contra / ready_with_verdict) if ready_with_verdict else 0

        # Wishlist / profile adoption
        active_profiles = conn.execute(
            "SELECT COUNT(*) c FROM user_profiles "
            "WHERE height_cm IS NOT NULL OR build IS NOT NULL OR usual_size IS NOT NULL"
        ).fetchone()["c"]
        wishlist_users = conn.execute("SELECT COUNT(DISTINCT user_id) c FROM wishlist").fetchone()["c"]

        # Last batch run + freshness
        last_run = conn.execute("SELECT * FROM pipeline_runs ORDER BY run_id DESC LIMIT 1").fetchone()
        last_run = dict(last_run) if last_run else None

        # Stalest verdict age
        stalest = conn.execute("SELECT MIN(computed_at) c FROM verdicts").fetchone()["c"]
        stalest_age_hours = round((time.time() - stalest) / 3600, 1) if stalest else None

        # Simulated A/B — clearly labeled prototype-only.
        # Values are illustrative deltas expressed as ranges we'd expect from
        # the Phase 4 plan; NOT real experimental results.
        ab_prototype = {
            "note": "PROTOTYPE-ONLY illustrative deltas (no real experiment ran)",
            "confidence_assisted_conversion_delta_pct": 3.4,
            "return_rate_delta_pct": -1.8,   # negative = fewer returns
            "wishlist_add_delta_pct": 0.2,
            "review_submission_delta_pct": -0.5,
        }
    finally:
        conn.close()

    return {
        "coverage": {
            "by_group": by_group,
            "verdict_distribution": dict(by_verdict),
            "overall_coverage_pct": round(100 * sum(g["ready"] for g in by_group.values()) /
                                          max(1, sum(g["total"] for g in by_group.values()))),
        },
        "helpfulness": {
            "overall_positive_pct": overall_helpfulness,
            "total_votes": total_votes,
            "per_sku": per_sku_helpfulness[:20],
        },
        "ai_contradiction": {
            "rate_pct": ai_contradiction_rate,
            "contradicting_count": ai_contra,
            "ready_with_verdict_count": ready_with_verdict,
        },
        "adoption": {
            "profiles_created": active_profiles,
            "wishlist_users": wishlist_users,
        },
        "batch_pipeline": {
            "last_run": last_run,
            "stalest_verdict_age_hours": stalest_age_hours,
        },
        "ab_prototype": ab_prototype,
    }


def _alerts_response():
    """
    Guardrail alert engine (Wk15 D3-D4). Returns firing alerts with severity
    and an actionable message. Not PagerDuty — the mechanism, honestly.
    """
    a = _analytics_response()
    alerts = []

    hp = a["helpfulness"]["overall_positive_pct"]
    if hp is not None and hp < ALERT_THRESHOLDS["helpfulness_positive_min"] * 100:
        alerts.append({
            "severity": "warning",
            "code": "HELPFULNESS_LOW",
            "message": f"Overall helpfulness positive rate {hp}% is below the {int(ALERT_THRESHOLDS['helpfulness_positive_min']*100)}% target. Consider reviewing lowest-scoring SKUs.",
            "action": "Investigate the lowest-helpfulness SKUs in the dashboard.",
        })

    cov = a["coverage"]["overall_coverage_pct"]
    if cov < ALERT_THRESHOLDS["coverage_min"] * 100:
        alerts.append({
            "severity": "warning",
            "code": "COVERAGE_LOW",
            "message": f"Verdict coverage {cov}% is below the {int(ALERT_THRESHOLDS['coverage_min']*100)}% target.",
            "action": "Check the batch pipeline for skipped SKUs.",
        })

    stale = a["batch_pipeline"]["stalest_verdict_age_hours"]
    if stale is not None and stale > ALERT_THRESHOLDS["stale_cache_hours"]:
        alerts.append({
            "severity": "warning",
            "code": "STALE_CACHE",
            "message": f"Stalest verdict is {stale}h old (threshold: {ALERT_THRESHOLDS['stale_cache_hours']}h).",
            "action": "Trigger the nightly batch pipeline.",
        })

    contra = a["ai_contradiction"]["rate_pct"]
    if contra > ALERT_THRESHOLDS["ai_contradiction_max"] * 100:
        alerts.append({
            "severity": "info",
            "code": "AI_CONTRADICTION_HIGH",
            "message": f"{contra}% of SKUs with verdicts disagree with Myntra AI Size Rec. This is a coordination signal, not necessarily a bug.",
            "action": "Route findings to the AI Size Rec team for reconciliation.",
        })

    last_run = a["batch_pipeline"]["last_run"]
    if last_run:
        last_run_age_hours = round((time.time() - last_run["finished_at"]) / 3600, 1)
        if last_run_age_hours > ALERT_THRESHOLDS["insufficient_batch_hours"]:
            alerts.append({
                "severity": "critical",
                "code": "BATCH_JOB_STALLED",
                "message": f"Batch pipeline last completed {last_run_age_hours}h ago (threshold: {ALERT_THRESHOLDS['insufficient_batch_hours']}h).",
                "action": "Investigate the batch job — page on-call.",
            })

    return {
        "count": len(alerts),
        "highest_severity": max((a["severity"] for a in alerts), default="none",
                                 key=lambda s: ["none", "info", "warning", "critical"].index(s)),
        "alerts": alerts,
        "thresholds": ALERT_THRESHOLDS,
    }


_LATENCY_HISTOGRAM = []   # in-memory latency samples for the last N /confidence requests
_LATENCY_CAP = 5000


def _record_latency(ms):
    _LATENCY_HISTOGRAM.append(ms)
    if len(_LATENCY_HISTOGRAM) > _LATENCY_CAP:
        del _LATENCY_HISTOGRAM[:len(_LATENCY_HISTOGRAM) - _LATENCY_CAP]


def _latency_stats():
    if not _LATENCY_HISTOGRAM:
        return {"samples": 0, "p50_ms": None, "p95_ms": None, "p99_ms": None, "max_ms": None}
    sorted_samples = sorted(_LATENCY_HISTOGRAM)
    def pct(p):
        idx = min(len(sorted_samples) - 1, int(len(sorted_samples) * p / 100))
        return round(sorted_samples[idx], 2)
    return {
        "samples": len(sorted_samples),
        "p50_ms": pct(50),
        "p95_ms": pct(95),
        "p99_ms": pct(99),
        "max_ms": round(sorted_samples[-1], 2),
        "p95_target_ms": 100,
        "p95_meets_target": pct(95) <= 100,
    }


from collections import Counter


# -------------------- HTTP handler --------------------

class Handler(http.server.SimpleHTTPRequestHandler):
    def _send_json(self, status, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,PUT,DELETE,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return None

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,PUT,DELETE,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        p = parsed.path
        q = parse_qs(parsed.query)
        if p == "/" or p == "/confidence":
            self.path = "/panel.html"
            return super().do_GET()
        if p == "/confidence/api/catalog":
            return self._send_json(*_catalog_response())
        if p == "/confidence/api/profile":
            user_id = (q.get("user_id") or [None])[0]
            if not user_id:
                return self._send_json(400, {"error": "user_id_required"})
            profile = _get_profile(user_id)
            return self._send_json(200, {"profile": profile, "show_prompt": _should_show_prompt(profile)})
        if p.startswith("/confidence/api/confidence/"):
            sku = p.rsplit("/", 1)[-1]
            user_id = (q.get("user_id") or [None])[0]
            t0 = time.time()
            resp = _confidence_response(sku, user_id)
            _record_latency((time.time() - t0) * 1000)
            return self._send_json(*resp)
        if p.startswith("/confidence/api/product/"):
            sku = p.rsplit("/", 1)[-1]
            product = BY_SKU.get(sku)
            if not product:
                return self._send_json(404, {"error": "sku_not_found"})
            return self._send_json(200, product)
        if p == "/confidence/api/health":
            return self._send_json(*_health_response())
        if p == "/confidence/api/wishlist":
            user_id = (q.get("user_id") or [None])[0]
            if not user_id:
                return self._send_json(400, {"error": "user_id_required"})
            return self._send_json(200, {"items": _wishlist_get(user_id)})
        if p == "/confidence/api/compare/suggestions":
            user_id = (q.get("user_id") or [None])[0]
            if not user_id:
                return self._send_json(400, {"error": "user_id_required"})
            return self._send_json(200, _compare_suggestions(user_id))
        if p == "/confidence/api/compare/matrix":
            skus = (q.get("skus") or [""])[0].split(",")
            skus = [s.strip() for s in skus if s.strip()]
            user_id = (q.get("user_id") or [None])[0]
            return self._send_json(*_compare_matrix(skus, user_id))
        if p == "/confidence/api/compare/groups":
            return self._send_json(200, {"groups": COMPARISON_GROUPS})
        if p == "/confidence/api/analytics":
            return self._send_json(200, _analytics_response())
        if p == "/confidence/api/alerts":
            return self._send_json(200, _alerts_response())
        if p == "/confidence/api/latency":
            return self._send_json(200, _latency_stats())
        if p == "/confidence/dashboard":
            self.path = "/dashboard.html"
            return super().do_GET()
        return super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        payload = self._read_json()
        if payload is None:
            return self._send_json(400, {"error": "invalid_json"})
        if parsed.path == "/confidence/api/helpfulness":
            return self._send_json(*_record_helpfulness(payload))
        if parsed.path == "/confidence/api/profile/dismiss":
            return self._send_json(*_dismiss_prompt(payload.get("user_id")))
        if parsed.path == "/confidence/api/wishlist/add":
            return self._send_json(*_wishlist_add(payload.get("user_id"), payload.get("sku")))
        if parsed.path == "/confidence/api/wishlist/remove":
            return self._send_json(*_wishlist_remove(payload.get("user_id"), payload.get("sku")))
        return self._send_json(404, {"error": "not_found"})

    def do_PUT(self):
        parsed = urlparse(self.path)
        payload = self._read_json()
        if payload is None:
            return self._send_json(400, {"error": "invalid_json"})
        if parsed.path == "/confidence/api/profile":
            return self._send_json(*_put_profile(payload))
        return self._send_json(404, {"error": "not_found"})

    def do_DELETE(self):
        parsed = urlparse(self.path)
        q = parse_qs(parsed.query)
        if parsed.path == "/confidence/api/profile":
            user_id = (q.get("user_id") or [None])[0]
            return self._send_json(*_delete_profile(user_id))
        return self._send_json(404, {"error": "not_found"})

    def log_message(self, fmt, *args):
        pass


def serve(port=8744):
    os.chdir(STATIC_DIR)
    _ensure_wishlist_table()
    with socketserver.ThreadingTCPServer(("127.0.0.1", port), Handler) as httpd:
        httpd.allow_reuse_address = True
        print(f"Confidence Engine listening on http://127.0.0.1:{port}/confidence")
        httpd.serve_forever()


if __name__ == "__main__":
    serve()
