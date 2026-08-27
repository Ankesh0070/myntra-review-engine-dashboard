# -*- coding: utf-8 -*-
import csv, os, sqlite3, sys, re

sys.stdout.reconfigure(encoding='utf-8')
csv.field_size_limit(2_000_000)

BASE = r"C:\Users\Ankesh\OneDrive\Desktop\Grad project 2\discovery-engine\raw-data"
DB_PATH = r"C:\Users\Ankesh\OneDrive\Desktop\Grad project 2\discovery-engine\review-engine\reviews.db"

if os.path.exists(DB_PATH):
    os.remove(DB_PATH)

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

cur.execute("""
CREATE TABLE reviews (
    rid INTEGER PRIMARY KEY,
    source TEXT,
    date TEXT,
    rating TEXT,
    sentiment TEXT,
    author TEXT,
    title TEXT,
    text TEXT
)
""")
cur.execute("""
CREATE VIRTUAL TABLE reviews_fts USING fts5(
    title, text, content='reviews', content_rowid='rid'
)
""")

def rating_to_sentiment(rating_str, default='Unknown'):
    try:
        r = float(rating_str)
    except (TypeError, ValueError):
        return default
    if r >= 4:
        return 'Positive'
    if r <= 2:
        return 'Negative'
    return 'Neutral'

def clean(s):
    return (s or '').strip()

rows_buffer = []

def flush():
    if not rows_buffer:
        return
    cur.executemany(
        "INSERT INTO reviews (source, date, rating, sentiment, author, title, text) VALUES (?,?,?,?,?,?,?)",
        rows_buffer
    )
    rows_buffer.clear()

def add(source, date, rating, sentiment, author, title, text):
    text = clean(text)
    if not text:
        return
    rows_buffer.append((source, clean(date), clean(rating), sentiment, clean(author), clean(title), text))
    if len(rows_buffer) >= 5000:
        flush()

# 1. Google Play Store
path = os.path.join(BASE, "playstore-strict-filtered.csv")
n0 = 0
with open(path, encoding='utf-8-sig', newline='') as f:
    for row in csv.DictReader(f):
        add("Google Play Store", row.get('date'), row.get('score'),
            rating_to_sentiment(row.get('score')), row.get('userName'), '', row.get('text'))
        n0 += 1
print(f"Google Play Store: {n0}")

# 2. YouTube
path = os.path.join(BASE, "youtube-strict-filtered.csv")
n0 = 0
with open(path, encoding='utf-8-sig', newline='') as f:
    for row in csv.DictReader(f):
        add("YouTube", row.get('published_at'), '', 'Unknown',
            row.get('author'), row.get('video_title'), row.get('text'))
        n0 += 1
print(f"YouTube: {n0}")

# 3. PissedConsumer
path = os.path.join(BASE, "pissedconsumer-strict-filtered.csv")
n0 = 0
with open(path, encoding='utf-8-sig', newline='') as f:
    for row in csv.DictReader(f):
        add("PissedConsumer", row.get('date'), '', 'Negative',
            row.get('author'), row.get('title'), row.get('text'))
        n0 += 1
print(f"PissedConsumer: {n0}")

# 4. ConsumerComplaints.in
path = os.path.join(BASE, "consumercomplaints-in-strict-filtered.csv")
n0 = 0
with open(path, encoding='utf-8-sig', newline='') as f:
    for row in csv.DictReader(f):
        add("ConsumerComplaints.in", row.get('date'), '', 'Negative',
            row.get('complainant'), row.get('title'), row.get('text'))
        n0 += 1
print(f"ConsumerComplaints.in: {n0}")

# 5. Apple App Store
path = os.path.join(BASE, "apple-appstore-strict-filtered.csv")
n0 = 0
with open(path, encoding='utf-8-sig', newline='') as f:
    for row in csv.DictReader(f):
        add("Apple App Store", row.get('updated'), row.get('rating'),
            rating_to_sentiment(row.get('rating')), row.get('author'), row.get('title'), row.get('text'))
        n0 += 1
print(f"Apple App Store: {n0}")

# 6. ConsumerComplaintsCourt
path = os.path.join(BASE, "consumercomplaintscourt-strict-filtered.csv")
n0 = 0
with open(path, encoding='utf-8-sig', newline='') as f:
    for row in csv.DictReader(f):
        add("ConsumerComplaintsCourt", row.get('date'), '', 'Negative',
            row.get('complainant'), row.get('title'), row.get('text'))
        n0 += 1
print(f"ConsumerComplaintsCourt: {n0}")

# 7. Reddit
path = os.path.join(BASE, "reddit-chrome-strict-filtered.csv")
n0 = 0
with open(path, encoding='utf-8-sig', newline='') as f:
    for row in csv.DictReader(f):
        add("Reddit", '', '', 'Unknown', row.get('user'), row.get('post_title'), row.get('text'))
        n0 += 1
print(f"Reddit: {n0}")

flush()
conn.commit()

cur.execute("INSERT INTO reviews_fts (rowid, title, text) SELECT rid, title, text FROM reviews")
conn.commit()

cur.execute("SELECT COUNT(*) FROM reviews")
total = cur.fetchone()[0]
print(f"\nTOTAL INDEXED: {total}")

# ---- THEME KEYWORD TABLE (for aggregate 'what are top problems' style questions) ----
cur.execute("""
CREATE TABLE themes (
    theme TEXT PRIMARY KEY,
    pattern TEXT
)
""")
THEMES = {
    "Refund delay / not credited": r"refund.*(not|delay|pending|stuck|hold)|not.*refund",
    "Return rejected / quality check fraud": r"quality check|return.*(reject|declin|hold|fail)",
    "Wrong / fake / damaged product": r"wrong product|fake|duplicate|damaged|defective|counterfeit",
    "Delivery delay / not delivered": r"not delivered|delay|late deliver|marked delivered",
    "Account locked / blocked": r"account.*(lock|block|suspend|deactivat)",
    "Money deducted, order not placed": r"deducted.*(order not|not placed)|debited.*order not",
    "Customer support unresponsive": r"customer care|support.*(unresponsive|not helping|rude)|chatbot",
    "Size / fit issue": r"size|fit(ting)?",
    "Myntra credit / wallet issue": r"myntra credit|wallet.*(expir|stuck|refund)",
    "Delivery agent behaviour": r"delivery (boy|agent|executive).*(rude|refus|threat|abus)",
    "App / UI / login bug": r"app crash|login issue|bug|glitch",
    "Pricing / discount / coupon issue": r"coupon|discount|price.*(change|mismatch)|overcharg",
}
for theme, pattern in THEMES.items():
    cur.execute("INSERT INTO themes VALUES (?,?)", (theme, pattern))
conn.commit()

# ---- TAG EACH REVIEW WITH MATCHING THEMES (build-time cost, fast queries later) ----
cur.execute("ALTER TABLE reviews ADD COLUMN theme_tags TEXT DEFAULT ''")
conn.create_function("REGEXP", 2, lambda pattern, text: 1 if re.search(pattern, text or '', re.IGNORECASE) else 0)
print("\nTagging reviews with themes...")
for theme, pattern in THEMES.items():
    cur.execute(
        "UPDATE reviews SET theme_tags = theme_tags || ? WHERE (title || ' ' || text) REGEXP ?",
        (theme + '||', pattern)
    )
    conn.commit()
    print(f"  tagged: {theme}")

cur.execute("CREATE TABLE theme_counts (theme TEXT PRIMARY KEY, cnt INTEGER)")
for theme in THEMES:
    cur.execute(
        "SELECT COUNT(*) FROM reviews WHERE theme_tags LIKE ?",
        (f'%{theme}||%',)
    )
    cnt = cur.fetchone()[0]
    cur.execute("INSERT INTO theme_counts VALUES (?,?)", (theme, cnt))
    print(f"  {theme}: {cnt}")
conn.commit()

conn.close()
print("Index build complete ->", DB_PATH)
