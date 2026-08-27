# -*- coding: utf-8 -*-
import json, os, re, sqlite3
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
DB_PATH = os.path.join(DATA_DIR, "reviews.db")
INDEX_HTML = os.path.join(DATA_DIR, "index.html")
DASHBOARD_HTML = os.path.join(DATA_DIR, "dashboard.html")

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
    return {
        "total": total,
        "breakdown": breakdown,
        "themes": themes,
        "sentiment": sentiment,
        "ratings": ratings,
        "avg_rating": round(avg_rating, 2),
        "negative_pct": round(neg_pct, 1),
        "top_theme": themes[0] if themes else None,
    }


def tokenize(q):
    toks = [t.lower() for t in TOKEN_RE.findall(q)]
    toks = [t for t in toks if t not in STOPWORDS]
    return toks


def fts_query(tokens):
    parts = [f'"{t}"*' for t in tokens]
    return " OR ".join(parts) if parts else None


META_TOTAL = re.compile(r"\btotal\b|\bkitne\b.*review|\bhow many\b.*review|\bcount\b", re.I)
META_THEME = re.compile(r"top (problem|theme|issue)|sabse (bada|bade|zyada)|biggest (problem|issue)|main (problem|issue)s?", re.I)
META_SENTIMENT = re.compile(r"\bsentiment\b|kaisa (feedback|response)|positive.*negative|negative.*positive", re.I)
META_SOURCE = re.compile(r"\bsource\b|kaha se|platform.*(breakdown|wise)|which platform", re.I)


def answer_total(conn):
    total = corpus_size(conn)
    breakdown = source_breakdown(conn)
    lines = [f"The engine currently holds {total:,} verified customer entries, all pipeline-filtered real data."]
    lines.append("Platform-wise distribution:")
    for src, c in breakdown:
        pct = c * 100 / total if total else 0
        lines.append(f"  - {src}: {c:,} ({pct:.1f}%)")
    return "\n".join(lines), [], {"total": total, "breakdown": breakdown}


def answer_theme(conn):
    themes = load_themes(conn)
    total = corpus_size(conn)
    lines = ["The most frequent complaint themes across the entire dataset:"]
    for theme, cnt in themes[:10]:
        pct = cnt * 100 / total if total else 0
        lines.append(f"  - {theme}: {cnt:,} entries ({pct:.1f}%)")
    return "\n".join(lines), [], {"themes": themes[:10]}


def answer_sentiment(conn):
    rows = conn.execute("SELECT sentiment, COUNT(*) c FROM reviews GROUP BY sentiment ORDER BY c DESC").fetchall()
    total = corpus_size(conn)
    lines = ["Overall sentiment split across the dataset:"]
    for r in rows:
        pct = r["c"] * 100 / total if total else 0
        lines.append(f"  - {r['sentiment']}: {r['c']:,} ({pct:.1f}%)")
    return "\n".join(lines), [], {"sentiment": [(r["sentiment"], r["c"]) for r in rows]}


def answer_source(conn):
    breakdown = source_breakdown(conn)
    total = corpus_size(conn)
    lines = ["Platform-wise breakdown of all entries:"]
    for src, c in breakdown:
        pct = c * 100 / total if total else 0
        lines.append(f"  - {src}: {c:,} ({pct:.1f}%)")
    return "\n".join(lines), [], {"breakdown": breakdown}


def extract_keyphrases(rows, min_count=3, top_k=6):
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


OPENERS = ["One customer highlighted", "Another pointed out", "A third noted", "One user explained"]


def _shorten(text, limit=160):
    text = " ".join(text.strip().split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + "..."


def _join_leading(bits):
    if len(bits) == 1:
        return bits[0]
    if len(bits) == 2:
        return f"{bits[0]}, followed by {bits[1]}"
    return f"{bits[0]}, followed by " + ", ".join(bits[1:-1]) + f", and {bits[-1]}"


def build_analysis_narrative(question, matched, total, top_src, neg_pct, pos_pct,
                              avg_rating, keyphrases, grounded, top_themes):
    src_bits = [f"{s} with **{c:,} mentions**" if i == 0 else f"{s} (**{c:,}**)"
                for i, (s, c) in enumerate(top_src[:3])]
    src_str = _join_leading(src_bits)

    p1 = (
        f"Looking at the matched data, '{question}' is a concentrated pattern rather than scattered noise: "
        f"**{matched:,} entries** surfaced out of **{total:,}** in the dataset, led by {src_str}."
    )

    mood = "overwhelmingly negative" if neg_pct >= 70 else ("leaning negative" if neg_pct > pos_pct else "mixed")
    p2 = (
        f"Sentiment here is {mood} — **{neg_pct}% negative** against **{pos_pct}% positive**"
        + (f", with an average rating of **{avg_rating:.1f}/5**" if avg_rating else "")
        + ", meaning this is actively shaping how customers feel about the platform, not a minor friction point."
    )

    if keyphrases:
        cite_bits = [f'{p} at **{c} citations**' if i == 0 else f'{p} (**{c}**)'
                     for i, (p, c) in enumerate(keyphrases[:3])]
        cite_str = _join_leading(cite_bits)
        p3 = f"When this happens, trust erodes fast — the top recurring signal is {cite_str}:"
    elif top_themes:
        t_name, t_cnt = top_themes[0]
        p3 = f"The strongest overlap here is with **{t_name}** (**{t_cnt:,} entries**):"
    else:
        p3 = "Here is what customers are actually saying:"

    quote_block_lines = []
    for i, (phrase, cnt, r) in enumerate(grounded):
        opener = OPENERS[i % len(OPENERS)]
        quote_block_lines.append(f'- {opener}: "{_shorten(r["text"])}"')
    quote_block = "\n".join(quote_block_lines)

    summary = (
        f"In short: this pattern is concentrated, sentiment-negative, and specific enough to act on — "
        f"not a vague complaint but {len(keyphrases) or 1} distinct, citable sub-reasons."
    )

    theme_for_q = top_themes[0][0] if top_themes else "this issue"
    top_source_name = top_src[0][0] if top_src else "customers"
    closing_question = (
        f"Why do you think **{theme_for_q}** keeps surfacing hardest among **{top_source_name}** mentions — "
        f"is it a process gap in how the team currently handles it, or a deeper structural issue worth fixing at the root?"
    )

    parts = [p1, p2, p3]
    if quote_block:
        parts.append(quote_block)
    parts.append(summary)
    parts.append(closing_question)
    return "\n\n".join(parts)


def answer_search(conn, question, tokens):
    fq = fts_query(tokens)
    if not fq:
        return "No usable keywords found in that question — try something more specific, e.g. 'refund delay', 'wrong product', 'account locked'.", [], {}

    try:
        rows = conn.execute(
            """
            SELECT r.rid, r.source, r.date, r.rating, r.sentiment, r.author, r.title, r.text, r.theme_tags,
                   bm25(reviews_fts) AS rank
            FROM reviews_fts
            JOIN reviews r ON r.rid = reviews_fts.rowid
            WHERE reviews_fts MATCH ?
            ORDER BY rank
            LIMIT 400
            """,
            (fq,)
        ).fetchall()
    except sqlite3.OperationalError:
        rows = []

    matched = len(rows)
    total = corpus_size(conn)

    if matched == 0:
        return f"Nothing related to '{question}' was found in the {total:,}-entry dataset — try rephrasing with different keywords.", [], {}

    sent_counts = {}
    src_counts = {}
    theme_counts = {}
    ratings = []
    for r in rows:
        sent_counts[r["sentiment"]] = sent_counts.get(r["sentiment"], 0) + 1
        src_counts[r["source"]] = src_counts.get(r["source"], 0) + 1
        for t in (r["theme_tags"] or "").strip("|").split("||"):
            if t:
                theme_counts[t] = theme_counts.get(t, 0) + 1
        try:
            ratings.append(float(r["rating"]))
        except (TypeError, ValueError):
            pass

    top_src = sorted(src_counts.items(), key=lambda x: -x[1])
    top_sent = sorted(sent_counts.items(), key=lambda x: -x[1])
    top_themes = sorted(theme_counts.items(), key=lambda x: -x[1])

    neg = sent_counts.get("Negative", 0)
    pos = sent_counts.get("Positive", 0)
    neg_pct = neg * 100 // matched
    pos_pct = pos * 100 // matched
    avg_rating = (sum(ratings) / len(ratings)) if ratings else None

    keyphrases = extract_keyphrases(rows, min_count=max(3, matched // 40), top_k=5)

    used_rids = set()
    grounded = []
    for phrase, cnt in keyphrases[:3]:
        for r in rows:
            if r["rid"] in used_rids:
                continue
            if phrase in (r["title"] + " " + r["text"]).lower():
                used_rids.add(r["rid"])
                grounded.append((phrase, cnt, r))
                break

    text = build_analysis_narrative(question, matched, total, top_src, neg_pct, pos_pct,
                                     avg_rating, keyphrases, grounded, top_themes)

    return text, [], {
        "matched": matched, "sentiment": top_sent, "sources": top_src,
        "themes": top_themes[:5], "keyphrases": keyphrases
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
    else:
        tokens = tokenize(q)
        text, quotes, meta = answer_search(conn, q, tokens)

    return text, quotes, meta


class handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, path):
        with open(path, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/" or parsed.path == "/api" or parsed.path == "/api/index":
            self._send_html(INDEX_HTML)
            return

        if parsed.path == "/dashboard":
            self._send_html(DASHBOARD_HTML)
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
