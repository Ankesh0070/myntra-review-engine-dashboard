# Phase 1 + 2 + 3 — Fit Confidence Panel + Wishlist Compare View

Working prototype of the Confidence Engine's Phase 1 (Foundation: Fit Confidence Panel), Phase 2 (Personalization: Fit Profile + Real-Look Gallery), and Phase 3 (Comparison: Wishlist Compare View) from [ImplementationPlan.md](../../../ImplementationPlan.md), grounded in the 315K-review corpus in `reviews.db`.

## What's in the box

```
phase1/
├── nlp/
│   ├── fit_extractor.py       # P1 Wk1 D2-D3: extract fit-mentioning sentences (EN + Hindi/Hinglish)
│   ├── aspect_classifier.py   # P1 Wk1 D3-D4: aspect + polarity + fit direction
│   ├── bodytype_parser.py     # P1 Wk1 D4-D5: height/weight/size/build
│   ├── verdict_aggregator.py  # P1 Wk1 D5:    per-SKU verdict + confidence score
│   └── size_parser.py         # P2 Wk7:       per-size fit direction ("L fits, M runs small")
├── mock_catalog.py            # P1: 20 SKUs across apparel / footwear / non-apparel
├── mock_photos.py             # P2 Wk6: mock review photos with body-type tags + photo_type
├── brand_fallback.py          # P2 Wk7: brand-family fallback for below-threshold SKUs
├── compare_config.py          # P3 Wk9: data-driven comparison group definitions
├── batch_pipeline.py          # Nightly job: NLP → verdicts + photos + per-size + fallbacks
├── api_server.py              # /confidence/api/* endpoints on port 8744
├── panel.html                 # PDP + Confidence Panel + Wishlist + Compare Matrix
├── verdicts.db                # generated cache (schema: verdicts, sku_photos, user_profiles, fallback_verdicts, wishlist, helpfulness, pipeline_runs)
└── README.md
```

## Run it

```bash
cd discovery-engine/review-engine/phase1
python batch_pipeline.py        # ~7s over the 315K review corpus
python api_server.py             # http://127.0.0.1:8744/confidence
```

Open `http://127.0.0.1:8744/confidence`, pick any SKU from the sidebar. Click **Edit profile** to try personalization. Tap **Wishlist** on a PDP to add items — then the **Wishlist (N)** chip in the header opens the wishlist + compare suggestions modal.

## Phase 1 deliverables (Weeks 1-4)

| Week | Deliverable | Where |
|---|---|---|
| Wk1 D2-D3 | Fit-mention extractor (EN + Hindi/Hinglish) | `nlp/fit_extractor.py` |
| Wk1 D3-D4 | Aspect classification (fit_accuracy, fabric_quality, color, sleeve, length, material_feel, stitching) | `nlp/aspect_classifier.py` |
| Wk1 D4-D5 | Body-type signal parser | `nlp/bodytype_parser.py` |
| Wk1 D5 | Verdict aggregation with min-threshold + confidence formula | `nlp/verdict_aggregator.py` |
| Wk2 D1-D2 | Nightly batch pipeline → verdicts cache | `batch_pipeline.py` |
| Wk2 D3-D4 | Confidence Engine API (5 endpoints) | `api_server.py` |
| Wk2 D4-D5 | Fallback handling for no_reviews / no_fit_mentions / insufficient_data | `_confidence_response` |
| Wk3 D2-D5 | PDP mock, CTA, slide-up panel, verdict card, aspects, quotes, helpfulness | `panel.html` |
| Wk4 D1 | Non-apparel quality-only panel (EC-2.5) | `panel_mode` in API + panel.html |

## Phase 2 deliverables (Weeks 5-8)

| Week | Deliverable | Where |
|---|---|---|
| Wk5 D1-D2 | Fit Profile data model + CRUD API | `user_profiles` table + `_put_profile` / `_get_profile` / `_delete_profile` |
| Wk5 D2-D3 | Profile UI form (3 dropdowns, Save/Skip) | `#modal` in panel.html |
| Wk5 D3-D4 | Non-blocking prompt in panel + dismiss tracking + 3-strike stop | `_should_show_prompt`, `dismissPrompt()` |
| Wk5 D4-D5 | Profile edit flow with instant refresh | `saveProfile()` re-fetches verdict, re-renders panel |
| Wk5 D5 | Privacy delete | `deleteProfile()` + `_delete_profile` |
| Wk6 D1-D2 | Photo body-type tagging | `mock_photos.py` — every photo carries height/build/size |
| Wk6 D2-D3 | Photo classification (product_worn / product_flat / packaging / other) | API filters to worn+flat only (EC-3.4) |
| Wk6 D3-D4 | Personalized photo ordering + rare-body widening | `_photos_for_sku`, `_match_score` |
| Wk6 D4-D5 | Gallery UI with "Match" badges, empty state, no-profile fallback | Gallery section in `renderPanel` |
| Wk7 D1-D2 | Brand-family fallback engine | `brand_fallback.py` + `fallback_verdicts` table |
| Wk7 D2-D3 | Fallback UI (distinct styling, no confidence score shown) | `.verdict-card.fallback` + `.fallback-label` |
| Wk7 D3-D4 | Size-personalized verdict highlight | `per_size_json`, `size_highlight` in API + `.size-highlight` in panel |
| Wk7 D4-D5 | Oversized product handling (from Phase 1) | `style_note` + `.style-note` |

## Phase 3 deliverables (Weeks 9-12)

| Week | Deliverable | Where |
|---|---|---|
| Wk9 D1-D2 | Comparison group config (data-driven) with sub-category exclusions | `compare_config.py` |
| Wk9 D2-D3 | Wishlist scan → compare suggestions (top 3 groups, 2+ items, 200 recent) | `_compare_suggestions` |
| Wk9 D3-D4 | Comparison matrix API — price / fit / fabric / reviews / stock / return / quote | `_compare_matrix` |
| Wk9 D4-D5 | Live stock + return window (simulated deterministically for prototype) | `_simulate_stock`, `_simulate_return_window` |
| Wk9 D5 | Missing verdict handling — "Insufficient data" cell + `brand_fallback` inheritance | matrix `fit_verdict_source` field |
| Wk10 D1-D2 | "Compare N" CTA in wishlist modal, disabled state for single-item groups | `renderWishlistModal` in panel.html |
| Wk10 D2-D3 | Matrix layout — CSS grid, responsive, horizontally scrollable | `.compare-table` |
| Wk10 D3-D4 | Dimension rendering with color-coded fit badges | `renderCompareCell` |
| Wk10 D4-D5 | Live stock check → greyed-out ATB for out-of-stock (EC-4.4) | `.compare-atb-btn.disabled` |
| Wk10 D5 | Add-to-Bag per column | ATB row per column in matrix |
| Wk11 D1-D2 | Deep link: tap fit cell → open full Confidence Panel for that SKU | `cell.onclick` on `.fit-cell` |
| Wk11 D2-D3 | Unisex/gender handling — gender_split in comparison groups (EC-4.3) | `can_compare` + `_compare_suggestions` gender-key |
| Wk11 D3-D4 | Size-personalized fit in matrix — tag with user's usual size | `size_highlight` in matrix + `.size-personal-tag` |

## What's grounded in real data

- Verdicts are computed from **real fit-mentioning sentences** extracted from the 315K-review corpus by category-keyword association.
- Aspect polarity, fit direction, body-type signals, per-size directions — all extracted by the rule-based NLP pipeline, not fabricated.
- Sample quotes shown in the panel are actual sentences from the corpus.

What's honestly simulated (with mock data clearly labeled as such):
- Review **photos** — reviews.db has no images. The SVG placeholders carry body-type metadata so the filtering/ordering logic is real; only the pixels are placeholders.
- **Fit Profiles** — no real user accounts; user_id is a per-browser UUID stored in localStorage.

## Edge cases covered

| Case | Where it's handled | How to see it |
|---|---|---|
| **EC-1.1** No reviews | API returns `fallback_reason: no_reviews` | Would trigger if any SKU had zero keyword matches |
| **EC-1.2** No fit mentions | `aggregate` returns `no_fit_mentions` | Would trigger for SKUs with reviews but no fit vocabulary |
| **EC-1.3** Below threshold | `MIN_FIT_REVIEWS=10` gate | Click **New Launch — Anouk Chikankari Kurta** → Limited fit data + brand-family fallback |
| **EC-1.5** Mixed languages | Hindi/Hinglish keyword lists in extractor + aspect classifier | Extractor picks up "chhota nikla", "size sahi", "kapda ghatiya" |
| **EC-2.1** Intentionally oversized | `style_tag: "oversized"` on SKU → `style_note` in API | Click **Roadster Oversized Boxy T-shirt** — purple note in panel |
| **EC-2.5** Non-apparel | `panel_mode: "quality_only"` | Click **Fastrack Analog Watch** — no fit section, no gallery |
| **EC-3.1** No photos for SKU | Empty state in gallery | Chikankari kurta has no photos in mock data |
| **EC-3.2** No body-type signals | Photo carries `null` fields; gallery caption says "no body-type shared" | Some mock photos are deliberately null-signal |
| **EC-3.3** Rare body type | `photo_match_mode: "widened"` — match radius expanded from ±5cm to ±8cm | Set profile height to 185cm / broad; gallery mode shows "widened" |
| **EC-3.4** Irrelevant photos | API filters to `photo_type IN ('product_worn','product_flat')` | Packaging and "other" photos never render |
| **EC-5.1** Extreme body type | Same widening flow as EC-3.3 | Set profile to 185cm/broad/XXL |
| **EC-5.2** Profile refusal | Dismiss counter → after 3 dismissals `show_profile_prompt=false` | Click × on prompt 3 times |
| **EC-5.3** Outdated profile | "Edit profile" always visible in header | Header button opens modal pre-filled with current values |
| **EC-5.4** Conflicting inputs | Deliberately no validation — profile accepts any combo | Try height=152, size=XXL, build=slim — saves without complaint |
| **EC-5.5** Data privacy | Explicit "Delete my fit profile" button | Modal footer — permanent delete via DELETE endpoint |
| **EC-4.1** Single item in group | Wishlist modal shows disabled Compare button with tooltip; suggestions API excludes 1-item groups | Wishlist one solo jean and one solo watch — group is "Other" with disabled Compare |
| **EC-4.3** Sub-category / gender mismatch | `can_compare` gate + gender-keyed suggestions; incompatible pair rejected 400 | Try comparing sneakers vs heels → 400; men's kurta + women's kurta land in different suggestion groups |
| **EC-4.4** Out of stock in user's size | Matrix cell shows "✗ Size M out of stock"; Add-to-Bag button greyed and disabled | Cycle through matrix — ~20% of items simulated OOS deterministically per user size |
| **EC-4.5** Missing verdict in one column | Matrix cell shows "Insufficient data" badge; if brand_fallback exists, cell shows fallback verdict + "Best guess" tag | Compare Anouk Yellow Kurta vs Anouk Chikankari Kurta (sparse) |
| **EC-4.6** Price live at request time | `_compare_matrix` reads price from catalog per request, not from cache | Change `mock_catalog.CATALOG[i]["price"]`, re-request matrix |
| **EC-8.3** Extreme wishlists | `MAX_WISHLIST_SCAN=200` limit on suggestions scan; footer notes cap when hit | Add 200+ items; footer says "scan capped at 200 most recent" |
| **EC-7.1** Stale cache | `cache_age_seconds > 86400` → yellow warning banner | Wait 24h or manually update `verdicts.computed_at` |
| **EC-9.3** Mobile real estate | Slide-up overlay with grip handle | Resize browser <720px |
| **EC-9.4** Accessibility | ARIA labels, semantic buttons, Esc closes panel + modal | Tab through with keyboard |

## API surface

| Endpoint | Purpose |
|---|---|
| `GET /confidence/api/catalog` | All 20 SKUs with current verdict status |
| `GET /confidence/api/product/{sku}` | SKU metadata |
| `GET /confidence/api/confidence/{sku}?user_id=…` | Full verdict payload — pass `user_id` for personalization |
| `POST /confidence/api/helpfulness` | Body: `{sku, user_id, vote: +1\|-1}` |
| `GET /confidence/api/health` | Coverage %, last batch run, profiles created, photos indexed, fallbacks computed |
| **`GET /confidence/api/profile?user_id=…`** | Read Fit Profile + `show_prompt` |
| **`PUT /confidence/api/profile`** | Body: `{user_id, height_cm, build, usual_size}` — nullable fields |
| **`DELETE /confidence/api/profile?user_id=…`** | Permanent delete (EC-5.5) |
| **`POST /confidence/api/profile/dismiss`** | Body: `{user_id}` — increments dismiss counter (EC-5.2) |
| **`GET /confidence/api/wishlist?user_id=…`** | Recent 200 wishlisted items |
| **`POST /confidence/api/wishlist/add`** | Body: `{user_id, sku}` |
| **`POST /confidence/api/wishlist/remove`** | Body: `{user_id, sku}` |
| **`GET /confidence/api/compare/suggestions?user_id=…`** | Wishlist scanned → top 3 comparison groups with 2+ items |
| **`GET /confidence/api/compare/matrix?skus=A,B,C&user_id=…`** | Matrix for 2-4 SKUs — validates same comparison group + gender split |
| **`GET /confidence/api/compare/groups`** | Full comparison group config (for admin/debug) |

## Response shape (`/api/confidence/{sku}?user_id=…`)

Phase 2 adds these fields on top of Phase 1's shape:

```json
{
  "profile": { "user_id": "…", "height_cm": 163, "build": "medium", "usual_size": "M", "prompt_dismiss_count": 0 } | null,
  "show_profile_prompt": true,
  "photos": [ { "photo_id": "…", "sku": "…", "photo_type": "product_worn",
                "height_cm": 163, "build": "medium", "size": "M",
                "reviewer_name": "Priya", "svg_data_uri": "data:image/svg+xml;base64,…" } ],
  "photo_match_count": 7,
  "photo_match_mode": "matched" | "widened" | "no_profile" | "none" | "n/a",
  "size_highlight": { "size": "M", "direction": "runs_small", "mention_count": 4 } | null,
  "brand_fallback": { "fit_verdict": "runs_small", "sibling_count": 1,
                       "source_description": "Based on 1 similar Anouk Cotton Kurta items" } | null
}
```

## Tunable Phase 1+2 config

- `MIN_FIT_REVIEWS = 10` in `nlp/verdict_aggregator.py` — A/B testable 5/10/15 (Wk2 D2-D3)
- `MAJORITY_THRESHOLD = 0.60` in `nlp/verdict_aggregator.py` — direction majority gate
- `MIN_SIBLINGS = 1` in `brand_fallback.py` — min brand siblings for a fallback
- `MAX_PROMPT_DISMISS = 3` in `api_server.py` — 3-strike prompt stop (EC-5.2)
- `RARE_BODY_WIDEN_CM = 8` in `api_server.py` — widening radius for rare body types (EC-3.3)
- `MAX_WISHLIST_SCAN = 200` in `api_server.py` — scan cap for large wishlists (EC-8.3)
- `MAX_COMPARE_ITEMS = 4` in `api_server.py` — max items in one comparison matrix
- `COMPARISON_GROUPS` in `compare_config.py` — add rows to define new comparable categories

## Phase 4 deliverables (Weeks 13-16)

| Week | Deliverable | Where |
|---|---|---|
| Wk14 D3-D4 | Body-type-correlated verdict split (EC-1.4) | `_body_correlated_split` in `verdict_aggregator.py`; UI banner in panel |
| Wk14 D4-D5 | Myntra AI Size Rec + contradiction detection (EC-6.3) | `MYNTRA_AI_SIZE_REC` in `mock_catalog.py`; `/api/confidence` returns `ai_contradiction`; UI shows both sides |
| Wk15 D3-D4 | Guardrail alert engine | `_alerts_response` in `api_server.py`; `/api/alerts` returns firing alerts |
| Wk15 D4-D5 | Scale/load test tool | `scale_test.py` — 500 req @ 16 wkrs → p95 55ms PASS |
| Wk13-14 | Helpfulness segmentation + coverage analytics | `_analytics_response`; `/api/analytics` |
| Wk16 | Analytics dashboard | `dashboard.html` at `/confidence/dashboard` |
| Wk16 | Final report + alert runbook + V2 roadmap | [Phase4Report.md](../../../Phase4Report.md) |

## What Phase 1+2+3+4 explicitly does NOT do

Held for real deployment (not the prototype):
- Real per-order review linkage (prototype uses category-keyword association)
- Real customer photos (prototype uses SVG placeholders with real body-type metadata)
- Distributed batch pipeline (prototype is single-process Python)
- Horizontally scaled API with Redis cache (prototype is single HTTPServer + SQLite)
- Real A/B experiment via Myntra's platform (prototype dashboard shows illustrative deltas)
- Real Myntra AI Size Rec integration (prototype uses mocked per-SKU recommendations)
- PagerDuty/Slack alert routing (prototype returns alerts via `/api/alerts` JSON)

## Known prototype limitations

- Reviews → SKUs association is by category keyword. Production would use per-order review linkage.
- Per-size direction extraction is conservative and produces empty results on most SKUs — free-text Play Store reviews rarely name sizes cleanly. `size_highlight` will be null for most SKUs; the panel gracefully hides the highlight when it doesn't fire.
- Review photos are SVG placeholders. Body-type metadata attached to each is real (drawn from a fixed distribution); the pixels are illustrative only.
- Single-process Python batch job; production would be Spark/Beam over billions of reviews.
