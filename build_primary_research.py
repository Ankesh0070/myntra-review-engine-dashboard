# -*- coding: utf-8 -*-
import os, sqlite3, sys

sys.stdout.reconfigure(encoding='utf-8')

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reviews.db")

# Structured insights extracted from the 6 qualitative interviews + 21-response survey
# in discovery-engine/primary-research/. Each row: (theme, source, insight, quote)
INSIGHTS = [
    ("Size / fit issue", "Survey (n=21)",
     "Fit/sizing uncertainty remains the #1 stated reason (48%, 10/21) users hesitate to move a wishlist item to cart, but the expanded sample shows the gap versus the #2 blocker ('No immediate urgency', 38%) is much narrower than the original 14-response sample suggested — fit is the largest single blocker, not a runaway winner.",
     ""),
    ("Size / fit issue", "Interview 5 — Garima Dubey",
     "Some users deliberately order one size larger specifically to avoid the return/refund process, planning to get it altered locally instead.",
     "I always order one size larger to avoid dealing with refunds and exchanges."),
    ("Size / fit issue", "Interview 3 — Siri",
     "Users with a saved account profile rely on Myntra's automatic size-suggestion instead of manually checking size charts.",
     "It will show me directly, like 'S will fit you', 'M will fit you'."),
    ("Size / fit issue", "Survey (n=21)",
     "86% of survey respondents (18/21) said seeing real customer review photos filtered by their own height/body type would increase purchase confidence, with 0% saying it wouldn't help — the strongest positive-response feature signal in the survey, and unchanged in strength as the sample grew from 14 to 21.",
     ""),
    ("Reviews & trust in authenticity", "Interview 1 — Fardeen Ali",
     "Authenticity trust versus Flipkart is named as Myntra's core differentiator — users believe Myntra ships what it shows, unlike some competitors.",
     "Myntra Flipkart ke tarah nahi hai ki dikhta kuch aur hai, bhejta kuch aur hai."),
    ("Reviews & trust in authenticity", "Cross-interview (6/6 respondents)",
     "As-received customer review photos overriding catalog photos is the single most repeated finding across all six interviews — it can kill a purchase decision outright.",
     "Most of the times, the dresses they show in the photos are totally different when we receive it."),
    ("Reviews & trust in authenticity", "Interview 6 — Ayushi",
     "Review scarcity, not just poor reviews, is its own blocker — some products simply don't have enough reviews to build confidence, and this alone can permanently block a purchase.",
     "Not every item has detailed reviews; only a few do, even on Myntra."),
    ("Reviews & trust in authenticity", "Interview 5 — Garima Dubey",
     "A minimum star-rating threshold acts as a hard cutoff before a product is even considered (4.0+ for this respondent, 3.5+ for another interviewee).",
     "I check the rating — it should be at least above 4 stars."),
    ("Pricing / discount / coupon issue", "Interview 2 — Astha Kumari",
     "A meaningful segment believes Myntra manipulates wishlist prices as a dark pattern — inflating price once interest is signaled — and has stopped using the wishlist feature as a direct result.",
     "The platform realizes you want to buy it and doesn't drop the price."),
    ("Pricing / discount / coupon issue", "Interview 1 — Fardeen Ali",
     "Small price advantages (1–2%) are enough to justify a wishlist add, but only a real sale-level discount (15–20%) converts intent into an actual purchase.",
     ""),
    ("Pricing / discount / coupon issue", "Interview 5 — Garima Dubey",
     "Some users believe sale 'discounts' are largely anchored — the MRP is inflated before the markdown, making the displayed discount misleading.",
     "They will list the original price as 7,000 rupees. Then they discount it down to 2,500 rupees."),
    ("Wishlist behavior & purchase triggers", "Cross-interview (6 interviews)",
     "Purchase-trigger types split into at least four distinct patterns: deal-hunters (wait for a discount threshold), occasion-buyers (buy only for an upcoming event), buffer-stockers (buy ahead of need), and trend/hype-curiosity buyers (driven by repeated feed exposure).",
     ""),
    ("Wishlist behavior & purchase triggers", "Interview 1 — Fardeen Ali",
     "Wishlist purchase intent decays emotionally over roughly 1–3 months even when the underlying intent to buy technically persists.",
     "Dhire-dhire woh feeling dabta ja raha hai."),
    ("Wishlist behavior & purchase triggers", "Interview 4 — Harpreet Kaur",
     "Some users deliberately use wishlist/cart dwell time as a self-administered 'need vs. want' filter, treating patience itself as a decision-making tool.",
     "I put things in the wishlist or cart just to test whether it's a need or a want."),
    ("Wishlist behavior & purchase triggers", "Interview 6 — Ayushi / Survey (n=21)",
     "Wardrobe-coherence — whether a new item will match existing clothing — is a real shortlisting criterion, confirmed by 76% of survey respondents (16/21) who at least occasionally hesitate on standalone pieces for this reason (52% Occasionally + 24% Frequently).",
     "I don't want to buy something and then realize I have nothing to wear it with."),
    ("Notifications & re-engagement", "Interview 1 — Fardeen Ali",
     "No price-drop notification exists for wishlist/cart items — users have missed real sales purely from lack of visibility into price movement.",
     ""),
    ("Notifications & re-engagement", "Interview 4 — Harpreet Kaur",
     "Myntra's existing stock-scarcity alerts ('running low on stock') already function as a real conversion trigger, confirming the notification mechanism itself works when present.",
     "That kind of alert is a bit of a trigger sometimes. It can either make the sale or break the sale."),
    ("Notifications & re-engagement", "Interview 5 — Garima Dubey",
     "A WhatsApp-based alert channel is preferred over in-app push notifications, since app notifications get lost in general phone-notification noise.",
     "We can't keep opening the Myntra app all the time for notifications."),
    ("Delivery serviceability", "Interview 5 — Garima Dubey",
     "Delivery serviceability gaps by pincode are a structurally invisible friction — users who can't place an order at all never generate a complaint, they're just silently excluded.",
     "They don't deliver to several pincodes where I frequently try to order."),
    ("Social proof (peer vs influencer)", "Interview 4 — Harpreet Kaur",
     "Peer/family opinion and influencer/celebrity content can have opposite effects on the same person — one respondent said friends make zero difference while a favorite influencer causes an instant near-purchase impulse.",
     "Friends and relatives make zero difference... but if I see my favorite influencer or actress wearing it, my behavior shifts instantly."),
    ("Social proof (peer vs influencer)", "Survey (n=21)",
     "Across the broader survey sample, peer validation is rated 'Low' (decide independently) by 52% (11/21), 'Moderate' by 38% (8/21), and 'Critical' by 10% (2/21). The independent decision-making pattern dominates, but the 'Critical' segment doubled (from 1 to 2 respondents) in the expanded sample — a small but real share treats peer validation as a hard purchase gate, enough to design for, not enough to build the whole flow around.",
     ""),
    ("Return / exchange experience", "Interview 3 — Siri",
     "For some users, return/exchange availability is a hard binary purchase gate, not just a risk-mitigation backup — no return option means no purchase, regardless of how much they like the item.",
     "If there is nothing, no exchange, no return, I don't order no matter how much I like that dress."),
    ("Feature requests", "Interview 6 — Ayushi",
     "A 3D/virtual try-on feature (referencing Lenskart's face try-on) was requested organically and unprompted, repeated twice by the same respondent — a stronger signal than the same idea receiving a lukewarm reaction when interviewer-suggested in a different interview.",
     "I would love a 3D trial feature where you can upload your photo to see how an outfit looks on you."),
    ("Feature requests", "Survey (n=21)",
     "Top requested non-monetary features to clear a wishlist faster (expanded sample): Smart Folders/Boards by occasion pulls ahead at 52% (11/21), followed by Side-by-Side Product Comparison at 38% (8/21), Size-Specific Scarcity Alerts at 24% (5/21), 2-Hour Size Hold at 14% (3/21), and 1-Tap 'Ask Friends' WhatsApp poll at 10% (2/21). Smart Folders is now the clear #1 feature ask — no longer tied with Compare as it appeared in the 14-response cut.",
     ""),
    ("Wishlist behavior & purchase triggers", "Survey (n=21)",
     "'No immediate urgency or event to wear it right now' emerges as the second-largest wishlist-to-bag blocker in the expanded sample at 38% (8/21) — nearly matching fit uncertainty (48%). This validates the occasion-buyer persona identified in the interviews as a large, quantifiable segment, and reframes the wishlist-conversion problem as partly a timing/context problem, not only a fit-confidence problem.",
     ""),
    ("Delivery serviceability", "Survey (n=21)",
     "24% of respondents (5/21) name 'checking which item offers the fastest delivery' as their #1 comparison frustration when weighing 3–4 similar saved items — tied with 'conflicting user reviews' (also 24%) as the second-most-frustrating comparison friction after fit-figuring (38%). This is an unprompted user-frustration signal validating that speed-of-delivery visibility inside the wishlist is a real, self-reported pain point, not just an M-Express marketing angle.",
     ""),
]

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()
cur.execute("DROP TABLE IF EXISTS primary_research")
cur.execute("""
CREATE TABLE primary_research (
    id INTEGER PRIMARY KEY,
    theme TEXT,
    source TEXT,
    insight TEXT,
    quote TEXT
)
""")
cur.executemany("INSERT INTO primary_research (theme, source, insight, quote) VALUES (?,?,?,?)", INSIGHTS)
conn.commit()

cur.execute("SELECT COUNT(*) FROM primary_research")
print(f"Loaded {cur.fetchone()[0]} primary research insights into {DB_PATH}")

cur.execute("SELECT theme, COUNT(*) FROM primary_research GROUP BY theme ORDER BY COUNT(*) DESC")
for theme, cnt in cur.fetchall():
    print(f"  {theme}: {cnt}")

conn.close()
