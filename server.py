# -*- coding: utf-8 -*-
import json, os, random, re, sqlite3, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

sys.stdout.reconfigure(encoding='utf-8')

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "reviews.db")
PORT = 8743

STOPWORDS = set("""
a an the is are was were be been being to of in on for with and or but if then so
i you he she it we they this that these those my your his her its our their me him
them what which who whom how why when where do does did doing have has had
please tell show give find search about kya hai ka ki ke ko se me mein aur ya
kyu kyun kaisa kaise kitna kitne batao bata sabse bada zyada kaunsa konsa hota
hoti rehta rehti chahiye hota hain hain? mujhe humein hume ek main abhi
""".split())

TOKEN_RE = re.compile(r"[a-zA-Z]{2,}")

PHRASE_STOPWORDS = STOPWORDS | set("""
get got one also really even still much many time experience app myntra store
review great good bad nice thing things way day days good's very just
""".split())


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def load_themes(conn):
    rows = conn.execute("SELECT theme, cnt FROM theme_counts ORDER BY cnt DESC").fetchall()
    return [(r["theme"], r["cnt"]) for r in rows]


def theme_rank_and_share(conn, theme_name):
    """Where does this theme rank among all tracked complaint themes, and what share of the
    whole corpus does it represent — used to answer 'how common/serious is X' questions."""
    if not theme_name:
        return None
    themes = load_themes(conn)
    total = corpus_size(conn)
    for i, (name, cnt) in enumerate(themes, 1):
        if name == theme_name:
            return {"rank": i, "of": len(themes), "pct": (cnt * 100 / total) if total else 0, "cnt": cnt}
    return None


def corpus_size(conn):
    return conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]


def source_breakdown(conn, where="", params=()):
    q = f"SELECT source, COUNT(*) c FROM reviews {where} GROUP BY source ORDER BY c DESC"
    return [(r["source"], r["c"]) for r in conn.execute(q, params).fetchall()]


def rating_distribution(conn):
    rows = conn.execute(
        """
        SELECT CAST(ROUND(CAST(rating AS REAL)) AS INTEGER) AS bucket, COUNT(*) c
        FROM reviews
        WHERE rating != ''
        GROUP BY bucket
        ORDER BY bucket
        """
    ).fetchall()
    return [(r["bucket"], r["c"]) for r in rows if r["bucket"] is not None and 1 <= r["bucket"] <= 5]


def sentiment_breakdown(conn):
    rows = conn.execute("SELECT sentiment, COUNT(*) c FROM reviews GROUP BY sentiment ORDER BY c DESC").fetchall()
    return [(r["sentiment"], r["c"]) for r in rows]


def dashboard_data(conn):
    total = corpus_size(conn)
    breakdown = source_breakdown(conn)
    themes = load_themes(conn)
    sentiment = sentiment_breakdown(conn)
    ratings = rating_distribution(conn)
    rated_total = sum(c for _, c in ratings)
    avg_rating = (sum(b * c for b, c in ratings) / rated_total) if rated_total else 0
    neg = dict(sentiment).get("Negative", 0)
    neg_pct = neg * 100 / total if total else 0

    pr_themes = conn.execute(
        "SELECT theme, COUNT(*) c FROM primary_research GROUP BY theme ORDER BY c DESC"
    ).fetchall()
    pr_total = sum(r["c"] for r in pr_themes)

    return {
        "total": total,
        "breakdown": breakdown,
        "themes": themes,
        "sentiment": sentiment,
        "ratings": ratings,
        "avg_rating": round(avg_rating, 2),
        "negative_pct": round(neg_pct, 1),
        "top_theme": themes[0] if themes else None,
        "primary_research": {
            "total_insights": pr_total,
            "interview_count": 6,
            "survey_count": 14,
            "themes": [(r["theme"], r["c"]) for r in pr_themes],
        },
    }


def tokenize(q):
    toks = [t.lower() for t in TOKEN_RE.findall(q)]
    toks = [t for t in toks if t not in STOPWORDS]
    return toks


def fts_query(tokens):
    # OR of tokens, each as a prefix match for recall
    parts = [f'"{t}"*' for t in tokens]
    return " OR ".join(parts) if parts else None


META_TOTAL = re.compile(r"\btotal\b|\bkitne\b.*review|\bhow many\b.*review|\bcount\b", re.I)
META_THEME = re.compile(r"top (problem|theme|issue)|sabse (bada|bade|zyada)|biggest (problem|issue)|main (problem|issue)s?", re.I)
META_SENTIMENT = re.compile(r"\bsentiment\b|kaisa (feedback|response)|positive.*negative|negative.*positive", re.I)
META_SOURCE = re.compile(r"\bsource\b|kaha se|platform.*(breakdown|wise)|which platform", re.I)
META_PRIMARY_RESEARCH = re.compile(r"primary research|user interview|interviews?\b|survey\b|qualitative", re.I)

# ---- Question-intent detection (run on the raw question, before stopword stripping) ----
WHY_RE = re.compile(r"\bwhy\b|\bkyu+n?\b|\breason(s)?\s+(for|behind)\b", re.I)
HOWCOMMON_RE = re.compile(r"how common|how often|how many (people|users|customers|entries)|kitne log|kitna common", re.I)
SEVERITY_RE = re.compile(r"how (bad|big|serious)\b|\bis\b.{0,40}\bproblem\b|kitna bada|kitna serious", re.I)


def split_compare_topics(question):
    """Detect an explicit A-vs-B comparison question and split it into two search topics."""
    m = re.search(r"(.+?)\s+(?:vs\.?|versus)\s+(.+)", question, re.I)
    if m:
        return m.group(1).strip(" ?"), m.group(2).strip(" ?")
    m = re.search(r"compare\s+(.+?)\s+(?:and|with|to)\s+(.+)", question, re.I)
    if m:
        return m.group(1).strip(" ?"), m.group(2).strip(" ?")
    return None


def _fmt_structured(direct, data_points, context=""):
    """Build a structured answer string: Direct Answer → Key Data Points → Context Summary."""
    sections = [f"**Direct Answer:** {direct}"]
    if data_points:
        sections.append("**Key Data Points:**")
        sections.append("\n".join(f"- {dp}" for dp in data_points))
    if context:
        sections.append(f"**Context Summary:** {context}")
    return "\n\n".join(sections)


def answer_total(conn):
    total = corpus_size(conn)
    breakdown = source_breakdown(conn)
    top_src, top_c = breakdown[0]
    pct = top_c * 100 / total if total else 0
    direct = f"The dataset contains **{total:,}** customer entries across **{len(breakdown)}** platforms."
    dps = []
    for src, cnt in breakdown[:5]:
        sp = cnt * 100 / total if total else 0
        dps.append(f"**{src}** — {cnt:,} entries ({sp:.0f}%)")
    ctx = f"Largest source is {top_src} at {pct:.0f}% of total volume. All entries are Myntra-specific customer reviews and complaints."
    return _fmt_structured(direct, dps, ctx), [], {"total": total, "breakdown": breakdown}


def answer_theme(conn):
    themes = load_themes(conn)
    total = corpus_size(conn)
    direct = f"The top complaint theme is **{themes[0][0]}** with {themes[0][1]:,} entries."
    dps = []
    for t, c in themes[:6]:
        pct = c * 100 / total if total else 0
        dps.append(f"**{t}** — {c:,} entries ({pct:.1f}%)")
    ctx = f"These {len(themes)} themes were extracted from {total:,} entries. The top 3 alone account for {sum(c for _, c in themes[:3]):,} entries."
    return _fmt_structured(direct, dps, ctx), [], {"themes": themes[:10]}


def answer_sentiment(conn):
    rows = conn.execute("SELECT sentiment, COUNT(*) c FROM reviews GROUP BY sentiment ORDER BY c DESC").fetchall()
    total = corpus_size(conn)
    by_sent = {r["sentiment"]: r["c"] for r in rows}
    neg = by_sent.get("Negative", 0)
    pos = by_sent.get("Positive", 0)
    neu = by_sent.get("Neutral", 0)
    neg_pct = neg * 100 / total if total else 0
    pos_pct = pos * 100 / total if total else 0
    neu_pct = neu * 100 / total if total else 0
    direct = f"Overall sentiment skews **{neg_pct:.0f}% negative** vs **{pos_pct:.0f}% positive** across {total:,} entries."
    dps = [
        f"**Negative** — {neg:,} entries ({neg_pct:.0f}%)",
        f"**Positive** — {pos:,} entries ({pos_pct:.0f}%)",
        f"**Neutral** — {neu:,} entries ({neu_pct:.0f}%)",
    ]
    ctx = "Sentiment is derived from star ratings (1-2 = Negative, 3 = Neutral, 4-5 = Positive) and complaint-platform labels."
    return _fmt_structured(direct, dps, ctx), [], {"sentiment": [(r["sentiment"], r["c"]) for r in rows]}


def answer_source(conn):
    breakdown = source_breakdown(conn)
    total = corpus_size(conn)
    top_src, top_c = breakdown[0]
    pct = top_c * 100 / total if total else 0
    direct = f"**{top_src}** dominates at **{pct:.0f}%** of all {total:,} entries."
    dps = []
    for src, cnt in breakdown:
        sp = cnt * 100 / total if total else 0
        dps.append(f"**{src}** — {cnt:,} entries ({sp:.0f}%)")
    ctx = f"Data was collected from {len(breakdown)} platforms, all filtered for Myntra-specific customer content only."
    return _fmt_structured(direct, dps, ctx), [], {"breakdown": breakdown}


def answer_primary_research(conn):
    total_pr = conn.execute("SELECT COUNT(*) FROM primary_research").fetchone()[0]
    themes = conn.execute(
        "SELECT theme, COUNT(*) c FROM primary_research GROUP BY theme ORDER BY c DESC"
    ).fetchall()
    direct = f"Across **6 user interviews** and a **14-response survey**, **{total_pr}** structured insights were captured."
    dps = []
    for r in themes[:5]:
        dps.append(f"**{r['theme']}** — {r['c']} insights")
    dps.append("Top finding: as-received review photos overriding catalog images is the #1 repeated blocker (6/6 respondents)")
    ctx = "Primary research covers qualitative depth-interviews + a quantitative wishlist-behavior survey. Sample skews 5:1 female — gender-linked patterns need male validation."
    return _fmt_structured(direct, dps, ctx), [], {"total": total_pr, "themes": [(r["theme"], r["c"]) for r in themes]}


def ensure_primary_research_fts(conn):
    """Behavioral/decision-making questions (e.g. 'how do users compare shortlisted
    products') can't be answered from complaint-mining data — that only exists in the
    curated interview/survey insights. Index primary_research with a porter stemmer so
    'compare'/'comparison', 'shortlisted'/'shortlisting' etc. match each other."""
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS primary_research_fts "
        "USING fts5(insight, quote, theme, source, tokenize='porter unicode61')"
    )
    empty = conn.execute("SELECT COUNT(*) FROM primary_research_fts").fetchone()[0] == 0
    if empty:
        conn.execute(
            "INSERT INTO primary_research_fts(rowid, insight, quote, theme, source) "
            "SELECT id, insight, quote, theme, source FROM primary_research"
        )
        conn.commit()


def _tok_in_text(tok, text_low):
    """Crude stem-agnostic substring check — good enough for a 24-row curated table."""
    tok = tok.lower()
    variants = {tok}
    if tok.endswith("ing") and len(tok) > 5:
        variants.add(tok[:-3])
    if tok.endswith("ed") and len(tok) > 4:
        variants.add(tok[:-2])
        variants.add(tok[:-1])
    if tok.endswith("es") and len(tok) > 4:
        variants.add(tok[:-2])
    elif tok.endswith("s") and len(tok) > 3:
        variants.add(tok[:-1])
    if any(v in text_low for v in variants):
        return True
    prefix = tok[:5] if len(tok) >= 5 else tok
    return prefix in text_low


def find_relevant_primary_research(conn, tokens, limit=4):
    """Search primary_research and keep only rows with >=2 distinct query-token overlaps
    (or all tokens, for a 1-token query) — filters out accidental single-word hits like
    a complaint question sharing the word 'refund' with an unrelated interview insight."""
    fq = fts_query(tokens)
    if not fq:
        return []
    try:
        rows = conn.execute(
            """
            SELECT pr.id, pr.theme, pr.source, pr.insight, pr.quote, bm25(primary_research_fts) AS rank
            FROM primary_research_fts
            JOIN primary_research pr ON pr.id = primary_research_fts.rowid
            WHERE primary_research_fts MATCH ?
            ORDER BY rank
            LIMIT 10
            """,
            (fq,)
        ).fetchall()
    except sqlite3.OperationalError:
        return []

    min_overlap = min(2, len(tokens))
    matches = []
    for r in rows:
        combined = f"{r['theme']} {r['insight']} {r['quote']}".lower()
        overlap = sum(1 for t in tokens if _tok_in_text(t, combined))
        if overlap >= min_overlap:
            matches.append(r)
        if len(matches) >= limit:
            break
    return matches


def answer_from_primary_research(conn, question, matches):
    top = matches[0]
    direct = top["insight"]
    dps = []
    for m in matches:
        line = f"**{m['source']}** — {m['insight']}"
        if m["quote"]:
            line += f' — *"{m["quote"]}"*'
        dps.append(line)
    ctx = (
        "Sourced from qualitative primary research (6 user interviews + 14-response survey), "
        "not complaint/review mining — this kind of decision-making behavior isn't something users "
        "complain about, so it doesn't show up in the review dataset."
    )
    text = _fmt_structured(direct, dps, ctx)
    return text, [], {
        "source": "primary_research",
        "matches": [{"theme": m["theme"], "source": m["source"], "insight": m["insight"]} for m in matches],
    }


def _strip_attribution(text):
    """Remove source-attribution markers like (6/14), (57%, 8/14), (n=14), etc."""
    text = re.sub(r'\s*\([^)]*\d+/\d+[^)]*\)', '', text)
    text = re.sub(r'\s*\(n\s*=\s*\d+\)', '', text)
    text = re.sub(r'\s*\(\d+\s+respondents?\)', '', text)
    text = re.sub(r'\s*\(\d+\s+of\s+\d+\)', '', text)
    text = re.sub(r'\b\d{3,},?\d*\s+entries\b', 'entries', text)
    return text.strip()


def answer_combined(conn, question, tokens, pr_matches, search_result):
    """Query analyse → Data analyse → Similar content find → Concise summary → Insight answer.
    Merges primary research + complaint-mining into one insight-driven answer."""
    has_pr = bool(pr_matches)
    has_reviews = search_result is not None and search_result.get("matched", 0) > 0

    if not has_pr and not has_reviews:
        if search_result is None:
            return "No usable keywords found — try something specific like 'refund delay', 'wrong product', 'account locked'.", [], {}
        return "No entries matched in the dataset — try different keywords.", [], {}

    pr_insights = [_strip_attribution(m["insight"]) for m in (pr_matches or [])]
    pr_quotes = [m["quote"] for m in (pr_matches or []) if m["quote"]]

    # ── Step 1: Direct Answer (concise insight, not data dump) ──
    if has_pr:
        direct = pr_insights[0]
    else:
        driver = search_result.get("driver") or "multiple factors"
        driver2 = search_result.get("driver2")
        neg_pct = search_result["neg_pct"]
        top_theme = search_result["top_themes"][0][0] if search_result.get("top_themes") else None

        if WHY_RE.search(question):
            reason = f"**{driver}**" + (f" and **{driver2}**" if driver2 else "")
            if top_theme and top_theme.lower() != driver:
                direct = f"The core reason is **{top_theme}** — most frequently customers mention {reason}."
            else:
                direct = f"The primary driver is {reason}, with **{neg_pct}%** negative sentiment."
        elif (HOWCOMMON_RE.search(question) or SEVERITY_RE.search(question)) and top_theme:
            rank_info = theme_rank_and_share(conn, top_theme)
            if rank_info:
                direct = (
                    f"This is a significant issue — **{top_theme}** ranks "
                    f"**#{rank_info['rank']} of {rank_info['of']}** complaint themes "
                    f"at **{rank_info['pct']:.1f}%** of the dataset."
                )
            else:
                direct = f"This topic carries **{neg_pct}%** negative sentiment in customer feedback."
        else:
            if top_theme:
                direct = (
                    f"**{top_theme}** is the dominant concern here — "
                    f"customers most frequently mention **{driver}**, "
                    f"and **{neg_pct}%** of related feedback is negative."
                )
            else:
                direct = f"The most common pattern is **{driver}**, with **{neg_pct}%** negative sentiment."

    # ── Step 2: Key Data Points (insight sentences, not raw data) ──
    dps = []

    for ins in pr_insights[1:4]:
        dps.append(ins)

    if has_reviews:
        kps = search_result.get("keyphrases", [])
        themes = search_result.get("top_themes", [])
        neg_pct = search_result["neg_pct"]

        if has_pr:
            if themes:
                line = f"Customer reviews reinforce this — **{themes[0][0]}** is the top related complaint theme"
                if neg_pct > 0:
                    line += f", with **{neg_pct}%** negative sentiment"
                dps.append(line)
            if len(themes) > 1:
                dps.append(f"Also closely linked to **{themes[1][0]}** as a related concern")
        else:
            if kps:
                top_kps = [p for p, _ in kps[:3]]
                if len(top_kps) >= 2:
                    dps.append(
                        f"Customers most frequently mention **{top_kps[0]}** and **{top_kps[1]}**"
                        + (f", followed by **{top_kps[2]}**" if len(top_kps) > 2 else "")
                    )
                else:
                    dps.append(f"The most frequently mentioned pattern is **{top_kps[0]}**")
            if themes and len(themes) > 1:
                dps.append(f"This is closely linked to **{themes[1][0]}** as a related concern")

    if pr_quotes:
        dps.append(f'*"{pr_quotes[0]}"*')

    ctx = "Based on analysis of customer reviews, complaints, user interviews, and survey data."
    return _fmt_structured(direct, dps, ctx), [], {}


def extract_keyphrases(rows, min_count=3, top_k=6):
    """Analyze the retrieved documents themselves to surface recurring sub-reasons —
    this is the 'analysis' step of the retrieve-then-analyze pipeline, not a fixed template."""
    bigram_counts = {}
    trigram_counts = {}
    for r in rows:
        text = (r["title"] + " " + r["text"]).lower()
        words = [w for w in TOKEN_RE.findall(text) if w not in PHRASE_STOPWORDS]
        for i in range(len(words) - 2):
            tg = (words[i], words[i + 1], words[i + 2])
            trigram_counts[tg] = trigram_counts.get(tg, 0) + 1
        for i in range(len(words) - 1):
            bg = (words[i], words[i + 1])
            bigram_counts[bg] = bigram_counts.get(bg, 0) + 1

    candidates = []
    for tg, c in sorted(trigram_counts.items(), key=lambda x: -x[1]):
        if c >= min_count:
            candidates.append((" ".join(tg), c))
    for bg, c in sorted(bigram_counts.items(), key=lambda x: -x[1]):
        if c >= min_count:
            phrase = " ".join(bg)
            candidates.append((phrase, c))

    # dedupe: skip a candidate if it substantially overlaps (shares >=50% of its own
    # words) with a phrase already picked — avoids listing "not credited", "refund not",
    # "credited account" etc as if they were 4 separate patterns when they're one.
    final = []
    for phrase, c in sorted(candidates, key=lambda x: -x[1]):
        pw = set(phrase.split())
        overlaps = any(
            len(pw & set(f[0].split())) / len(pw) >= 0.5
            for f in final
        )
        if overlaps:
            continue
        final.append((phrase, c))
        if len(final) >= top_k:
            break
    return final


def retrieve_and_analyze(conn, tokens, limit=400):
    """Retrieval + analysis step: run the FTS search and compute sentiment/source/theme
    breakdowns plus recurring keyphrases for the matched set. Returns None if the question
    had no usable keywords, or a dict with matched=0 if nothing matched."""
    fq = fts_query(tokens)
    if not fq:
        return None

    try:
        rows = conn.execute(
            """
            SELECT r.rid, r.source, r.date, r.rating, r.sentiment, r.author, r.title, r.text, r.theme_tags,
                   bm25(reviews_fts) AS rank
            FROM reviews_fts
            JOIN reviews r ON r.rid = reviews_fts.rowid
            WHERE reviews_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (fq, limit)
        ).fetchall()
    except sqlite3.OperationalError:
        rows = []

    matched = len(rows)
    if matched == 0:
        return {"matched": 0}

    sent_counts, src_counts, theme_counts = {}, {}, {}
    for r in rows:
        sent_counts[r["sentiment"]] = sent_counts.get(r["sentiment"], 0) + 1
        src_counts[r["source"]] = src_counts.get(r["source"], 0) + 1
        for t in (r["theme_tags"] or "").strip("|").split("||"):
            if t:
                theme_counts[t] = theme_counts.get(t, 0) + 1

    top_src = sorted(src_counts.items(), key=lambda x: -x[1])
    top_sent = sorted(sent_counts.items(), key=lambda x: -x[1])
    top_themes = sorted(theme_counts.items(), key=lambda x: -x[1])
    neg_pct = sent_counts.get("Negative", 0) * 100 // matched

    keyphrases = extract_keyphrases(rows, min_count=max(3, matched // 40), top_k=5)
    driver = keyphrases[0][0] if keyphrases else (top_themes[0][0] if top_themes else None)
    driver2 = keyphrases[1][0] if len(keyphrases) > 1 else (top_themes[1][0] if len(top_themes) > 1 else None)

    return {
        "matched": matched, "top_src": top_src, "top_sent": top_sent, "top_themes": top_themes,
        "neg_pct": neg_pct, "keyphrases": keyphrases, "driver": driver, "driver2": driver2,
        "top_source_name": top_src[0][0] if top_src else None,
    }


def _build_search_data_points(result):
    """Build common data-point bullets from a retrieve_and_analyze result."""
    dps = []
    if result["top_sent"]:
        sent_str = ", ".join(f"{s} {c}" for s, c in result["top_sent"][:3])
        dps.append(f"Sentiment split: {sent_str}")
    if result["keyphrases"]:
        kp_str = ", ".join(f"**{p}** ({c})" for p, c in result["keyphrases"][:4])
        dps.append(f"Recurring patterns: {kp_str}")
    if result["top_src"]:
        src_str = ", ".join(f"{s} ({c:,})" for s, c in result["top_src"][:3])
        dps.append(f"Top sources: {src_str}")
    if result["top_themes"]:
        th_str = ", ".join(f"{t} ({c})" for t, c in result["top_themes"][:3])
        dps.append(f"Related themes: {th_str}")
    return dps


def answer_search(conn, question, tokens):
    compare = split_compare_topics(question)
    if compare:
        return answer_compare(conn, *compare)

    result = retrieve_and_analyze(conn, tokens)
    total = corpus_size(conn)

    if result is None:
        return "No usable keywords found — try something specific like 'refund delay', 'wrong product', 'account locked'.", [], {}
    if result["matched"] == 0:
        return f"No entries matched '{question}' in the {total:,}-entry dataset — try different keywords.", [], {}

    matched = result["matched"]
    neg_pct = result["neg_pct"]
    driver = result["driver"] or "no single clear pattern"
    driver2 = result.get("driver2")
    top_source_name = result["top_source_name"] or "multiple platforms"
    top_theme_name = result["top_themes"][0][0] if result["top_themes"] else None
    pct_of_total = (matched / total * 100) if total else 0

    dps = _build_search_data_points(result)

    if WHY_RE.search(question):
        reason_clause = f"**{driver}**" + (f" and **{driver2}**" if driver2 else "")
        direct = f"The primary driver is {reason_clause}, appearing across **{matched:,}** entries (**{neg_pct}%** negative)."
        ctx = f"These patterns concentrate on **{top_source_name}**. Analysis based on {total:,} total entries."
    elif HOWCOMMON_RE.search(question) or SEVERITY_RE.search(question):
        rank_info = theme_rank_and_share(conn, top_theme_name)
        if rank_info:
            direct = (
                f"This is a significant issue — **{matched:,}** entries match, and **{top_theme_name}** "
                f"ranks **#{rank_info['rank']} of {rank_info['of']}** complaint themes at **{rank_info['pct']:.1f}%** "
                f"of the dataset."
            )
        else:
            direct = f"**{matched:,}** entries match (**{pct_of_total:.1f}%** of {total:,} total), **{neg_pct}%** negative."
        ctx = f"Sentiment is {neg_pct}% negative, concentrated on {top_source_name}."
    else:
        direct = (
            f"**{matched:,}** entries ({pct_of_total:.1f}% of dataset) relate to this topic, "
            f"**{neg_pct}%** negative, primarily driven by **{driver}**."
        )
        ctx = f"Most volume comes from **{top_source_name}**. Dataset total: {total:,} entries."

    text = _fmt_structured(direct, dps, ctx)
    return text, [], {
        "matched": matched, "sentiment": result["top_sent"], "sources": result["top_src"],
        "themes": result["top_themes"][:5], "keyphrases": result["keyphrases"]
    }


def answer_compare(conn, topic1, topic2):
    r1 = retrieve_and_analyze(conn, tokenize(topic1))
    r2 = retrieve_and_analyze(conn, tokenize(topic2))

    if not r1 or not r2 or r1["matched"] == 0 or r2["matched"] == 0:
        return "Not enough data on both topics to compare — try more specific terms for each.", [], {}

    m1, m2 = r1["matched"], r2["matched"]
    n1, n2 = r1["neg_pct"], r2["neg_pct"]
    bigger = topic1 if m1 >= m2 else topic2
    d1 = r1["driver"] or "–"
    d2 = r2["driver"] or "–"

    direct = f"**{bigger}** is the larger issue — **{max(m1,m2):,}** entries vs **{min(m1,m2):,}**."
    dps = [
        f"**{topic1}**: {m1:,} entries, {n1}% negative, top pattern: **{d1}**",
        f"**{topic2}**: {m2:,} entries, {n2}% negative, top pattern: **{d2}**",
    ]
    ctx = f"Both topics searched across the full {corpus_size(conn):,}-entry dataset."
    text = _fmt_structured(direct, dps, ctx)
    return text, [], {
        "topic1": {"name": topic1, "matched": m1, "neg_pct": n1},
        "topic2": {"name": topic2, "matched": m2, "neg_pct": n2},
    }


def build_answer(conn, question):
    q = question.strip()
    if not q:
        return "Ask something — e.g. 'how common is refund delay' or 'what are the top problems'.", [], {}

    if META_TOTAL.search(q):
        text, quotes, meta = answer_total(conn)
    elif META_THEME.search(q):
        text, quotes, meta = answer_theme(conn)
    elif META_SENTIMENT.search(q):
        text, quotes, meta = answer_sentiment(conn)
    elif META_SOURCE.search(q):
        text, quotes, meta = answer_source(conn)
    elif META_PRIMARY_RESEARCH.search(q):
        text, quotes, meta = answer_primary_research(conn)
    else:
        tokens = tokenize(q)
        compare = split_compare_topics(q)
        if compare:
            text, quotes, meta = answer_compare(conn, *compare)
        else:
            pr_matches = find_relevant_primary_research(conn, tokens)
            search_result = retrieve_and_analyze(conn, tokens)
            text, quotes, meta = answer_combined(conn, q, tokens, pr_matches, search_result)

    return text, quotes, meta


INDEX_HTML = os.path.join(HERE, "index.html")
DASHBOARD_HTML = os.path.join(HERE, "dashboard.html")
RAW_DATA_DIR = os.path.join(os.path.dirname(HERE), "raw-data")

DOWNLOADABLE_FILES = [
    ("myntra-all-sources-master.csv", "Combined master — all 7 sources unified"),
    ("playstore-strict-filtered.csv", "Google Play Store reviews"),
    ("youtube-strict-filtered.csv", "YouTube comments"),
    ("pissedconsumer-strict-filtered.csv", "PissedConsumer reviews"),
    ("consumercomplaints-in-strict-filtered.csv", "ConsumerComplaints.in complaints"),
    ("apple-appstore-strict-filtered.csv", "Apple App Store reviews"),
    ("consumercomplaintscourt-strict-filtered.csv", "ConsumerComplaintsCourt complaints"),
    ("reddit-chrome-strict-filtered.csv", "Reddit (Chrome-extracted) posts"),
]


def _human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


def _row_count(path):
    try:
        with open(path, "rb") as f:
            return sum(1 for _ in f) - 1
    except Exception:
        return None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _render_downloads_page(self):
        rows_html = []
        for fname, desc in DOWNLOADABLE_FILES:
            fpath = os.path.join(RAW_DATA_DIR, fname)
            if not os.path.exists(fpath):
                continue
            size = _human_size(os.path.getsize(fpath))
            rc = _row_count(fpath)
            rc_str = f"{rc:,} rows" if rc is not None else ""
            rows_html.append(
                f'<tr><td><a href="/download/{fname}" download>{fname}</a><div class="d">{desc}</div></td>'
                f'<td class="n">{rc_str}</td><td class="n">{size}</td>'
                f'<td><a class="btn" href="/download/{fname}" download>Download</a></td></tr>'
            )
        return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Downloads — Discovery Engine Datasets</title>
<style>
:root{{--pink:#FF3F6C;--ink:#282c3f;--muted:#94969f;--bg:#f5f5f6;--card:#fff;--border:#eaeaec}}
*{{box-sizing:border-box}}
body{{margin:0;font-family:'Segoe UI',-apple-system,sans-serif;background:var(--bg);color:var(--ink)}}
header{{background:linear-gradient(90deg,#FF3F6C 0%,#E82F5B 100%);padding:22px 32px;color:#fff;display:flex;justify-content:space-between;align-items:center;box-shadow:0 2px 8px rgba(0,0,0,.08)}}
header .brand{{font-size:22px;font-weight:800}}
header .brand span{{display:block;font-size:14px;font-weight:400;opacity:.85;margin-top:2px}}
.nav{{display:flex;gap:10px}}
.nav a{{color:#fff;background:rgba(255,255,255,.14);padding:8px 16px;border-radius:20px;font-size:13px;font-weight:700;text-decoration:none}}
.nav a:hover{{background:rgba(255,255,255,.26)}}
main{{max-width:960px;margin:0 auto;padding:28px 20px 80px}}
.card{{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:20px 24px;box-shadow:0 4px 16px rgba(40,44,63,.05)}}
h1{{margin:0 0 4px;font-size:20px}}
.sub{{color:var(--muted);font-size:13px;margin-bottom:20px}}
table{{width:100%;border-collapse:collapse;font-size:14px}}
th{{text-align:left;padding:10px 12px;font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);border-bottom:1px solid var(--border)}}
td{{padding:14px 12px;border-bottom:1px solid var(--border);vertical-align:top}}
td.n{{text-align:right;color:var(--muted);font-variant-numeric:tabular-nums}}
td a{{color:var(--ink);font-weight:700;text-decoration:none}}
td a:hover{{color:var(--pink)}}
td .d{{font-size:12px;color:var(--muted);font-weight:400;margin-top:2px}}
a.btn{{display:inline-block;background:var(--pink);color:#fff;padding:8px 14px;border-radius:6px;font-size:12px;font-weight:700;text-decoration:none;white-space:nowrap}}
a.btn:hover{{background:#E82F5B;color:#fff}}
</style></head><body>
<header>
  <div class="brand">Discovery Engine · Downloads<span>Pipeline-filtered clean datasets</span></div>
  <div class="nav"><a href="/">Ask</a><a href="/dashboard">Dashboard</a></div>
</header>
<main>
  <div class="card">
    <h1>Final datasets</h1>
    <div class="sub">All CSVs are UTF-8 encoded and pipeline-filtered (Myntra-relevance, spam removed, deduplicated across sources). Click any row to download.</div>
    <table>
      <thead><tr><th>File</th><th style="text-align:right">Rows</th><th style="text-align:right">Size</th><th></th></tr></thead>
      <tbody>{"".join(rows_html)}</tbody>
    </table>
  </div>
</main></body></html>"""

    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            with open(INDEX_HTML, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/api/ask":
            qs = parse_qs(parsed.query)
            question = qs.get("q", [""])[0]
            conn = get_conn()
            try:
                text, quotes, meta = build_answer(conn, question)
                total = corpus_size(conn)
            finally:
                conn.close()
            self._send_json({"answer": text, "quotes": quotes, "meta": meta, "corpus_size": total})
            return

        if parsed.path == "/downloads":
            body = self._render_downloads_page().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path.startswith("/download/"):
            fname = parsed.path.split("/download/", 1)[1]
            allowed = {f for f, _ in DOWNLOADABLE_FILES}
            if fname not in allowed:
                self.send_response(404); self.end_headers()
                self.wfile.write(b"File not in allowlist"); return
            fpath = os.path.join(RAW_DATA_DIR, fname)
            if not os.path.exists(fpath):
                self.send_response(404); self.end_headers()
                self.wfile.write(b"File not found on disk"); return
            size = os.path.getsize(fpath)
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
            self.end_headers()
            with open(fpath, "rb") as f:
                while True:
                    chunk = f.read(64 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            return

        if parsed.path == "/dashboard":
            with open(DASHBOARD_HTML, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/api/dashboard":
            conn = get_conn()
            try:
                data = dashboard_data(conn)
            finally:
                conn.close()
            self._send_json(data)
            return

        if parsed.path == "/api/stats":
            conn = get_conn()
            try:
                total = corpus_size(conn)
                breakdown = source_breakdown(conn)
                themes = load_themes(conn)[:8]
            finally:
                conn.close()
            self._send_json({"total": total, "breakdown": breakdown, "themes": themes})
            return

        self.send_response(404)
        self.end_headers()


if __name__ == "__main__":
    if not os.path.exists(DB_PATH):
        print("reviews.db not found — run build_index.py first")
        sys.exit(1)
    _init_conn = get_conn()
    try:
        ensure_primary_research_fts(_init_conn)
    finally:
        _init_conn.close()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Myntra Review Engine running at http://127.0.0.1:{PORT}")
    server.serve_forever()
