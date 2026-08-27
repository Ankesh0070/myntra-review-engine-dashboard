"""
Nightly batch pipeline.

Phase 1 (Week 2 D1-D2): NLP over reviews.db → per-SKU verdicts in verdicts.db.
Phase 2 (Week 6-7): also persists per-size direction, review photos with
body-type tags, and triggers brand-family fallback for insufficient SKUs.
"""
import os
import sqlite3
import time
import json
from collections import defaultdict

from nlp import (
    extract_fit_sentences, classify, fit_direction,
    parse_bodytype, aggregate, extract_size_directions,
)
from mock_catalog import CATALOG
from mock_photos import generate_all as generate_all_photos
from brand_fallback import apply_fallbacks

HERE = os.path.dirname(os.path.abspath(__file__))
REVIEWS_DB = os.path.abspath(os.path.join(HERE, "..", "reviews.db"))
VERDICTS_DB = os.path.join(HERE, "verdicts.db")

MAX_REVIEWS_PER_SKU = 800


def _init_verdicts_db():
    conn = sqlite3.connect(VERDICTS_DB)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS verdicts (
            sku TEXT PRIMARY KEY,
            status TEXT,
            fallback_reason TEXT,
            fit_count INTEGER,
            fit_verdict TEXT,
            confidence INTEGER,
            body_signal_count INTEGER,
            aspects_json TEXT,
            direction_json TEXT,
            sample_quotes_json TEXT,
            per_size_json TEXT,
            computed_at REAL
        );
        CREATE TABLE IF NOT EXISTS helpfulness (
            sku TEXT, user_id TEXT, vote INTEGER, created_at REAL,
            PRIMARY KEY (sku, user_id)
        );
        CREATE TABLE IF NOT EXISTS pipeline_runs (
            run_id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at REAL, finished_at REAL,
            skus_processed INTEGER, verdicts_ready INTEGER, verdicts_fallback INTEGER
        );
        CREATE TABLE IF NOT EXISTS sku_photos (
            photo_id TEXT PRIMARY KEY,
            sku TEXT,
            photo_type TEXT,
            height_cm INTEGER,
            build TEXT,
            size TEXT,
            reviewer_name TEXT,
            svg_data_uri TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_photos_sku ON sku_photos(sku);
        CREATE TABLE IF NOT EXISTS user_profiles (
            user_id TEXT PRIMARY KEY,
            height_cm INTEGER,
            build TEXT,
            usual_size TEXT,
            created_at REAL,
            updated_at REAL,
            prompt_dismiss_count INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS wishlist (
            user_id TEXT,
            sku TEXT,
            added_at REAL,
            PRIMARY KEY (user_id, sku)
        );
        CREATE INDEX IF NOT EXISTS idx_wishlist_user ON wishlist(user_id, added_at DESC);
    """)
    if "body_split_json" not in [r[1] for r in conn.execute("PRAGMA table_info(verdicts)")]:
        conn.execute("ALTER TABLE verdicts ADD COLUMN body_split_json TEXT")
    # Column-add for existing DBs from Phase 1 (per_size_json is new)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(verdicts)")]
    if "per_size_json" not in cols:
        conn.execute("ALTER TABLE verdicts ADD COLUMN per_size_json TEXT")
    conn.commit()
    return conn


def _reviews_for_sku(reviews_conn, sku):
    keywords = sku["match_keywords"]
    if not keywords:
        return []
    query = " OR ".join(f'"{k}"' for k in keywords)
    try:
        rows = reviews_conn.execute(
            "SELECT r.text FROM reviews_fts f JOIN reviews r ON r.rowid = f.rowid "
            "WHERE reviews_fts MATCH ? LIMIT ?",
            (query, MAX_REVIEWS_PER_SKU),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    return [row[0] for row in rows if row[0]]


def _analyze_review(text):
    fit_sents = extract_fit_sentences(text)
    aspects = {}
    fit_dir = None
    per_size_hits = {}
    for s in fit_sents:
        for aspect, pol in classify(s).items():
            existing = aspects.get(aspect)
            if existing == "neg" or pol == "neg":
                aspects[aspect] = "neg"
            elif existing == "pos" or pol == "pos":
                aspects[aspect] = "pos"
            else:
                aspects.setdefault(aspect, pol)
        d = fit_direction(s)
        if d and not fit_dir:
            fit_dir = d
        for size, direction in extract_size_directions(s).items():
            per_size_hits.setdefault(size, []).append(direction)
    return {
        "fit_sentences": fit_sents,
        "aspects": aspects,
        "fit_direction": fit_dir,
        "body_signals": parse_bodytype(text),
        "per_size_hits": per_size_hits,
    }


def _sample_quotes(reviews_analyzed, texts, limit=3):
    quotes = []
    for analyzed, text in zip(reviews_analyzed, texts):
        for s in analyzed["fit_sentences"]:
            clean = s.strip().strip(".!?")
            if 20 <= len(clean) <= 160 and clean not in quotes:
                quotes.append(clean)
                if len(quotes) >= limit:
                    return quotes
    return quotes


def _per_size_rollup(reviews_analyzed, min_hits=2):
    """Aggregate per-size direction hits across reviews into a majority call."""
    aggregated = defaultdict(list)
    for r in reviews_analyzed:
        for size, dirs in r["per_size_hits"].items():
            aggregated[size].extend(dirs)
    out = {}
    for size, dirs in aggregated.items():
        if len(dirs) < min_hits:
            continue
        counts = {"small": 0, "large": 0, "true": 0}
        for d in dirs:
            if d in counts:
                counts[d] += 1
        total = sum(counts.values())
        top_dir, top_count = max(counts.items(), key=lambda kv: kv[1])
        if top_count / total >= 0.55:
            out[size] = {
                "direction": {"small": "runs_small", "large": "runs_large", "true": "true_to_size"}[top_dir],
                "mention_count": total,
                "confidence": round(100 * top_count / total),
            }
    return out


def _persist_photos(v_conn, photos):
    v_conn.execute("DELETE FROM sku_photos")
    for p in photos:
        v_conn.execute(
            "INSERT INTO sku_photos VALUES (?,?,?,?,?,?,?,?)",
            (p["photo_id"], p["sku"], p["photo_type"], p["height_cm"],
             p["build"], p["size"], p["reviewer_name"], p["svg_data_uri"]),
        )
    v_conn.commit()


def run():
    started = time.time()
    reviews_conn = sqlite3.connect(REVIEWS_DB)
    v_conn = _init_verdicts_db()
    ready = fallback = 0

    for sku in CATALOG:
        texts = _reviews_for_sku(reviews_conn, sku)
        analyzed = [_analyze_review(t) for t in texts]
        verdict = aggregate(analyzed)
        quotes = _sample_quotes(analyzed, texts) if verdict["status"] == "ready" else []
        per_size = _per_size_rollup(analyzed) if verdict["status"] == "ready" else {}

        v_conn.execute(
            """INSERT OR REPLACE INTO verdicts
               (sku, status, fallback_reason, fit_count, fit_verdict, confidence,
                body_signal_count, aspects_json, direction_json, sample_quotes_json,
                per_size_json, body_split_json, computed_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                sku["sku"], verdict["status"], verdict["fallback_reason"],
                verdict["fit_count"], verdict["fit_verdict"], verdict["confidence"],
                verdict["body_signal_count"],
                json.dumps(verdict["aspects"]),
                json.dumps(verdict["direction_breakdown"]),
                json.dumps(quotes),
                json.dumps(per_size),
                json.dumps(verdict.get("body_split")),
                time.time(),
            ),
        )
        if verdict["status"] == "ready":
            ready += 1
        else:
            fallback += 1
        print(f"  {sku['sku']:14s} {sku['category']:12s} "
              f"-> {verdict['status']:12s} fit_count={verdict['fit_count']:3d} "
              f"verdict={verdict['fit_verdict'] or '-':14s} "
              f"conf={str(verdict['confidence'] or '-'):>3s} "
              f"sizes={list(per_size.keys())}")

    v_conn.execute(
        "INSERT INTO pipeline_runs (started_at, finished_at, skus_processed, verdicts_ready, verdicts_fallback) "
        "VALUES (?,?,?,?,?)",
        (started, time.time(), len(CATALOG), ready, fallback),
    )
    v_conn.commit()

    print("\nGenerating mock review photos with body-type tags...")
    photos = generate_all_photos()
    _persist_photos(v_conn, photos)
    print(f"  Persisted {len(photos)} photos across {len(set(p['sku'] for p in photos))} SKUs")

    v_conn.close()
    reviews_conn.close()

    print("\nComputing brand-family fallbacks for insufficient SKUs...")
    apply_fallbacks(VERDICTS_DB)

    print(f"\nDone in {time.time()-started:.1f}s. Ready: {ready}, Fallback: {fallback}, Total: {len(CATALOG)}")


if __name__ == "__main__":
    run()
