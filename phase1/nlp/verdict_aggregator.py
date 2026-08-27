"""
Phase 1 — Week 1 D5: Verdict aggregation.
Rule-based aggregation of per-review signals into a per-SKU verdict.

Config surfaces (tunable per Week 14 optimization):
- MIN_FIT_REVIEWS: minimum fit-mentioning reviews to publish a primary verdict
- MAJORITY_THRESHOLD: fraction required for a directional verdict (small/large/true)
- CONFIDENCE_FORMULA: fit_count / (fit_count + 10), capped 95
"""
from collections import Counter, defaultdict

MIN_FIT_REVIEWS = 10          # A/B testable in Phase 1 (5/10/15)
MAJORITY_THRESHOLD = 0.60     # >60% of directional votes required for a call
CONFIDENCE_CAP = 95


def aggregate(sku_reviews):
    """
    Input: list of dicts, each = {
        "fit_sentences": [...],
        "aspects": {aspect: polarity, ...},
        "fit_direction": "small" | "large" | "true" | None,
        "body_signals": {height_cm, weight_kg, size, build},
    }
    Output: verdict dict with all fields nullable.
    """
    fit_count = sum(1 for r in sku_reviews if r["fit_sentences"])
    if fit_count == 0:
        return _empty("no_fit_mentions")
    if fit_count < MIN_FIT_REVIEWS:
        return _empty("insufficient_data", fit_count=fit_count)

    directions = Counter(r["fit_direction"] for r in sku_reviews if r["fit_direction"])
    total_directional = sum(directions.values())
    fit_verdict = _direction_verdict(directions, total_directional)

    aspect_summary = _aspect_rollup(sku_reviews)
    body_signal_count = sum(1 for r in sku_reviews if any(r["body_signals"].values()))
    confidence = min(CONFIDENCE_CAP, round(100 * fit_count / (fit_count + 10)))

    # EC-1.4: when the overall verdict is fit_varies, check if the split
    # correlates with body-type — e.g., "5'6+ says true, under 5'4 says small".
    body_split = _body_correlated_split(sku_reviews, fit_verdict)

    return {
        "status": "ready",
        "fallback_reason": None,
        "fit_count": fit_count,
        "fit_verdict": fit_verdict,
        "direction_breakdown": dict(directions),
        "aspects": aspect_summary,
        "body_signal_count": body_signal_count,
        "confidence": confidence,
        "body_split": body_split,
    }


def _body_correlated_split(reviews, overall_verdict):
    """
    Only fires when overall_verdict == 'fit_varies' AND reviews split by body
    type. Returns None otherwise (production would use chi-squared / logistic).
    """
    if overall_verdict != "fit_varies":
        return None
    tall = {"small": 0, "large": 0, "true": 0}
    short = {"small": 0, "large": 0, "true": 0}
    broad = {"small": 0, "large": 0, "true": 0}
    slim = {"small": 0, "large": 0, "true": 0}
    for r in reviews:
        d = r.get("fit_direction")
        if not d or d not in tall:
            continue
        h = (r.get("body_signals") or {}).get("height_cm")
        b = (r.get("body_signals") or {}).get("build")
        if h and h >= 168: tall[d] += 1
        elif h and h < 158: short[d] += 1
        if b == "broad": broad[d] += 1
        elif b == "slim": slim[d] += 1

    findings = []
    for group_name, counts in (("Taller (5'6+)", tall), ("Shorter (under 5'2)", short),
                                ("Broader build", broad), ("Slim build", slim)):
        total = sum(counts.values())
        if total < 4:  # not enough signal
            continue
        top_dir, top_count = max(counts.items(), key=lambda kv: kv[1])
        if top_count / total >= 0.60:
            findings.append({
                "group": group_name,
                "direction": {"small":"runs_small","large":"runs_large","true":"true_to_size"}[top_dir],
                "count": total,
            })
    if len(findings) < 2:
        return None
    # Only report if the two groups disagree
    directions = {f["direction"] for f in findings}
    if len(directions) < 2:
        return None
    return findings


def _direction_verdict(directions, total):
    if total == 0:
        return "fit_varies"
    for d, count in directions.items():
        if count / total >= MAJORITY_THRESHOLD:
            return {"small": "runs_small", "large": "runs_large", "true": "true_to_size"}[d]
    return "fit_varies"


def _aspect_rollup(reviews):
    counts = defaultdict(lambda: {"pos": 0, "neg": 0, "neutral": 0})
    for r in reviews:
        for aspect, pol in r["aspects"].items():
            counts[aspect][pol] += 1
    rollup = []
    for aspect, c in counts.items():
        total = c["pos"] + c["neg"] + c["neutral"]
        if total < 3:
            continue
        pos_pct = round(100 * c["pos"] / total)
        neg_pct = round(100 * c["neg"] / total)
        signal = "positive" if pos_pct >= 60 else "negative" if neg_pct >= 60 else "mixed"
        rollup.append({
            "aspect": aspect,
            "signal": signal,
            "pos_pct": pos_pct,
            "neg_pct": neg_pct,
            "mention_count": total,
        })
    rollup.sort(key=lambda x: -x["mention_count"])
    return rollup


def _empty(reason, fit_count=0):
    return {
        "status": "insufficient",
        "fallback_reason": reason,
        "fit_count": fit_count,
        "fit_verdict": None,
        "direction_breakdown": {},
        "aspects": [],
        "body_signal_count": 0,
        "confidence": None,
    }


if __name__ == "__main__":
    sample_reviews = [
        {"fit_sentences": ["runs small"], "aspects": {"fit_accuracy": "neg", "fabric_quality": "pos"},
         "fit_direction": "small", "body_signals": {"height_cm": 168, "size": "M", "weight_kg": None, "build": None}}
        for _ in range(8)
    ] + [
        {"fit_sentences": ["fits perfect"], "aspects": {"fit_accuracy": "pos"},
         "fit_direction": "true", "body_signals": {"height_cm": None, "size": None, "weight_kg": None, "build": None}}
        for _ in range(4)
    ]
    import json
    print(json.dumps(aggregate(sample_reviews), indent=2))
