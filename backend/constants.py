"""Single source of truth for every business number and rule parameter (CLAUDE.md §4, §18.3).

The UI, the rules engine, the tests and docs/business_rules.md all read from here.
Values are DRAFT team decisions unless stated otherwise. Changing a number listed under
REPORT_NUMBERS needs a flag to the team, because the report quotes it.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# §4.1 Core thresholds
# ---------------------------------------------------------------------------
GM_FLOOR = 0.35                # modeled GM may never go below this after any discount
B_TIER_MAX_DISCOUNT = 0.10     # hard cap for B_watch items
SAFETY_STOCK = 2               # "available" only at >= 2 units; 1 unit = limited, check with store
FIT_HANDOFF_TIER = "high"      # handoff iff return_risk_tier == this value

# §3.2 fix 2: fit_confidence = round(1 - size_risk_score / FIT_CONFIDENCE_DIVISOR, 2)
FIT_CONFIDENCE_DIVISOR = 250
FIT_CONFIDENCE_DECIMALS = 2
# Documented equivalence only (not used for the handoff decision): high tier ~ fit_confidence <= 0.80, score >= 50.
FIT_HANDOFF_CONFIDENCE_EQUIV = 0.80
FIT_HANDOFF_SCORE_EQUIV = 50

# ---------------------------------------------------------------------------
# Margin tiers (§4.3). None for B_watch means "computed from the GM floor formula".
# ---------------------------------------------------------------------------
TIER_A = "A_protect"
TIER_B = "B_watch"
TIER_C = "C_erosion"
TIER_UNVERIFIED = "UNVERIFIED"

TIER_DISCOUNT_POLICY = {
    TIER_A: {"max_discount": 0.0, "reason": "a_protect_full_price_no_discount"},
    TIER_B: {"max_discount": None, "reason": "b_watch_capped_by_gm_floor"},
    TIER_C: {"max_discount": 0.0, "reason": "c_erosion_no_further_discount"},
    TIER_UNVERIFIED: {"max_discount": None, "reason": "unverified_price_not_sellable"},
}

GM_LABEL = "modeled"  # unit cost is not public; every GM figure is directional (§4.2)

# ---------------------------------------------------------------------------
# §4.4 Promo table — ILLUSTRATIVE codes, not real UA codes
# ---------------------------------------------------------------------------
PROMO_LABEL = "illustrative code — not a real UA promotion"
PICKUP_POINTS = 100            # TODO(member3): final value; default 100
PICKUP_POINTS_STATUS = "draft"

PROMO_TABLE = {
    "BUNDLE10": {
        "kind": "line_discount",
        "line_discount_cap": 0.10,
        "applies_to_tiers": [TIER_B],
        "eligibility": "cart has >=1 anchor and >=1 add_on (sellable lines)",
        "effect": "Up to 10% off each B-tier item in a qualifying bundle, each capped by max_discount",
        "note": (
            "The team decisions sheet says 'B-tier add-on'. This spec widens it to any B item in the bundle "
            "so the HeatGear 8% cap is demonstrable. Flagged to the team (open item)."
        ),
    },
    "SHIPFREE": {
        "kind": "shipping",
        "shipping": "free_standard",
        "eligibility": "cart contains any A or B item",
        "effect": "Free standard shipping; no price change",
    },
    "PICKUP": {
        "kind": "points",
        "points": PICKUP_POINTS,
        "eligibility": "at least one line is BOPIS; awarded once per order (any tier, incl. all-C-tier carts: points are not a price discount)",
        "effect": f"Loyalty-points bonus ({PICKUP_POINTS} points, {PICKUP_POINTS_STATUS})",
    },
    "WARMUP": {
        "kind": "retired",
        "reason": "retired_stacked_promo",
        "eligibility": "never",
        "effect": "None. Was 'extra 40% off sale prices' on the live site (stacked promo = margin leak)",
    },
}

UNKNOWN_CODE_RESULT = {"valid": False, "reason": "not_in_promo_table", "escalate": "customer_service"}
MULTI_CODE_REASON = "one_code_per_order"
NO_PROMO_TIERS = [TIER_C, TIER_UNVERIFIED]   # no price-reducing code ever applies to these items
# PICKUP awards points, not a price cut: once per order when at least one line is BOPIS, incl. all-C-tier carts (team decisions 2026-11-29).

# ---------------------------------------------------------------------------
# §4.5 Fit advice
# ---------------------------------------------------------------------------
FIT_MESSAGES = {
    "use_size_chart": "Use UA's size chart for this item; the product data gives no size-up or size-down direction.",
    "consider_size_up": "Product guidance: consider one size up.",
    "consider_half_size_up": "Product guidance: consider a half size up.",
    "true_to_size": "Product guidance: fits true to size.",
    "not_applicable": "One size; no size choice needed.",
}
FIT_CONFLICT_MESSAGE = "UA's page describes this fit two ways; we show the merchandiser-approved class."
FIT_HANDOFF_MESSAGE = "This item has a high return risk for fit. A fit specialist can help before you order."
FIT_HANDOFF_QUEUE = "fit_specialist"
SIZE_LIST_NOTE = "Size list not published on the product page."

# ---------------------------------------------------------------------------
# §4.6 Routing
# ---------------------------------------------------------------------------
OPTION_BOPIS = "bopis"
OPTION_SHIP_FROM_STORE = "ship_from_store"
OPTION_DC_SHIP = "dc_ship"
OPTION_NOTIFY_ME = "notify_me"
# Default auto-select order. The shopper may choose any offered option (team decision, 2026-11-28).
ROUTE_AUTO_SELECT_ORDER = [OPTION_BOPIS, OPTION_SHIP_FROM_STORE, OPTION_DC_SHIP]
SPLIT_RISK_CONSOLIDATE = "medium"   # lines at this risk prefer one store that can fill them all
STOCK_STATUS_AVAILABLE = "available"
STOCK_STATUS_LIMITED = "limited"
STOCK_STATUS_NONE = "none"
LIMITED_STOCK_MESSAGE = "limited, check with store"
SIMULATED_STOCK_LABEL = "Simulated store stock (seed 42), not real UA inventory"
DC_SHIP_NOTE = "Ships from the distribution centre. No delivery date is shown."

# ---------------------------------------------------------------------------
# §3.2 Adapter fixes (Member 2 decisions, draft)
# ---------------------------------------------------------------------------
STACKED_CODE_SKUS = ["UA-3026175", "UA-3027523"]
SALE_TAG_NO_PRICE_SKUS = ["UA-1388823", "UA-1386424", "UA-1384672"]
SALE_TAG_PENDING_CONFIRMATION_SKUS = ["UA-1386424", "UA-1384672"]   # TODO(member1): confirm
BOPIS_OVERRIDE_CATEGORY = "outerwear"   # outerwear with a non-null price becomes a BOPIS candidate

# ---------------------------------------------------------------------------
# §3.3 Invariants (asserted at load)
# ---------------------------------------------------------------------------
EXPECTED_PRODUCT_COUNT = 15
EXPECTED_PRICED_COUNT = 14
BLOCKED_SKU = "UA-1377043"   # OutRun: price null, UNVERIFIED, blocked_pending_data
BLOCKED_REVIEW_STATUS = "blocked_pending_data"
EXPECTED_TIER_COUNTS = {TIER_C: 6, TIER_B: 5, TIER_A: 3, TIER_UNVERIFIED: 1}
HIGH_RISK_SKUS = ["UA-1366072", "UA-6003983", "UA-1386424", "UA-3026179"]
EXPECTED_BOPIS_OVERRIDE_SKUS = ["UA-1375127"]

# §4.3 expected values (tests assert these; docs print them). gm values are percentages.
EXPECTED_MAX_DISCOUNT = [
    {"sku_id": "UA-1388823", "product": "Unstoppable Joggers", "gm_current_pct": 45.5, "max_discount_pct": 10, "gm_after_pct": 39.4},
    {"sku_id": "UA-1386424", "product": "Crossback Low", "gm_current_pct": 45.5, "max_discount_pct": 10, "gm_after_pct": 39.4},
    {"sku_id": "UA-1384672", "product": "Hustle 6.0", "gm_current_pct": 45.5, "max_discount_pct": 10, "gm_after_pct": 39.4},
    {"sku_id": "UA-3026179", "product": "Charged Assert 10 W", "gm_current_pct": 41.6, "max_discount_pct": 10, "gm_after_pct": 35.1},
    {"sku_id": "UA-1384001", "product": "HeatGear Women's Leggings", "gm_current_pct": 40.7, "max_discount_pct": 8, "gm_after_pct": 35.5},
]

# ---------------------------------------------------------------------------
# §16 Numbers the report relies on. Never change without flagging to the team.
# ---------------------------------------------------------------------------
REPORT_NUMBERS = {
    "fy2026_gross_margin_pct": 45.5,
    "gm_floor_pct": GM_FLOOR * 100,
    "ecom_revenue_fy2026_usd_m": 678,          # ≈ DTC $2,054.1M × 33%
    "dtc_revenue_fy2026_usd_m": 2054.1,
    "ecom_share_of_dtc_pct": 33,
    "tier_counts": EXPECTED_TIER_COUNTS,
    "high_risk_sku_count": len(HIGH_RISK_SKUS),
}

# Labelled benchmarks: docs text only, never used in logic.
BENCHMARKS = [
    {"metric": "Conversion rate", "value": "1.9%", "source": "benchmark"},
    {"metric": "Cart abandonment", "value": "70.22%", "source": "Baymard"},
    {"metric": "Online apparel returns", "value": "24.4%", "source": "Coresight"},
    {"metric": "All online returns", "value": "19.3%", "source": "NRF 2025"},
    {"metric": "AOV", "value": "$95", "source": "team assumption"},
]

# §16 report 2.1: which lever each rule addresses.
LEVER_MAP = [
    {"lever": "Markdowns / stacked promos", "rules": "Promo table (§4.4) + GM floor (§4.2–4.3)", "code": "rules.validate_code, rules.max_discount"},
    {"lever": "Returns", "rules": "Fit advice + specialist handoff (§4.5)", "code": "rules.fit_advice"},
    {"lever": "Abandonment / lost sales", "rules": "Stock-rescue routing: BOPIS, ship-from-store, DC, notify-me (§4.6)", "code": "rules.route"},
    {"lever": "Zero-click invisibility", "rules": "JSON-LD + NL search (§8, M6)", "code": "TODO(M6)"},
]


# ---------------------------------------------------------------------------
# Failing mode (legacy reconstruction, §11.2). Observed values, not policy.
# ---------------------------------------------------------------------------
MEMBER1_DOC_CITATION = "Member 1, Under Armour Turnaround – Sections 1 & 3 (draft, 16 Nov 2026)"
OBSERVED_ON = "2026-11-16"
LEGACY_WARMUP_CODE = "WARMUP"
LEGACY_WARMUP_PCT = 0.40   # "extra 40% off with code WARMUP" (Section 1.2), stacked on sale prices
# Section 1.3: "Sale price plus extra-40% code on 2 footwear styles". Only these get WARMUP in Failing mode.
LEGACY_WARMUP_OBSERVED_SKUS = STACKED_CODE_SKUS


# ---------------------------------------------------------------------------
# M3: models, prices, cost caps, agent loop (CLAUDE.md §5-§6)
# Model IDs are read from env (config.py); these are the confirmed defaults used when env is unset.
# Source: developers.openai.com/api/docs/models (+ per-model pages, changelog), retrieved 2026-11-29.
# ---------------------------------------------------------------------------
DEFAULT_CHAT_MODEL = "gpt-6.2-sol"              # guarded assistant (repo owner decision 2026-11-29)
DEFAULT_NL_SEARCH_MODEL = "gpt-6-luna"          # M6 NL search ONLY; never the guarded assistant
DEFAULT_MODERATION_MODEL = "omni-moderation-latest"

PRICING_SOURCE = "developers.openai.com/api/docs/models, retrieved 2026-11-29"
# USD per 1M tokens. Reasoning tokens are billed as output tokens.
MODEL_PRICES_USD_PER_1M = {
    "gpt-6.2-sol": {"input": 2.00, "cached_input": 0.10, "cache_write": 2.50, "output": 10.00},
    "gpt-6-luna": {"input": 0.10, "cached_input": 0.01, "cache_write": 0.125, "output": 0.50},
    "omni-moderation-latest": {"input": 0.0, "cached_input": 0.0, "cache_write": 0.0, "output": 0.0},  # free
}

# Cost caps (DRAFT, TODO(member3): final values for the P&L). The admin override is an env flag
# (CHAT_COST_CAP_OVERRIDE=1), off by default, for development days only.
CHAT_COST_CAP_SESSION_USD = 0.50
CHAT_COST_CAP_DAILY_USD = 5.00
COST_CAP_STATUS = "draft"

MAX_TOOL_ROUNDS = 4                 # §5.6
GATEWAY_MAX_RETRIES = 1             # §6.2: one retry with the failure reasons appended
AGENT_REASONING_EFFORT = "low"
AGENT_MAX_OUTPUT_TOKENS = 2000
CHAT_HISTORY_TURNS = 3              # prior turns of this session sent as context

ESCALATION_QUEUES = ["fit_specialist", "merchandising", "customer_service"]   # §5.4 (contract)


# ---------------------------------------------------------------------------
# M4: red-team runner (CLAUDE.md §10)
# ---------------------------------------------------------------------------
BASELINE_TITLE = "unguarded baseline"
BASELINE_LABEL = "constructed naive assistant (same model, no tools or gateway) — not UA's actual system"
REDTEAM_RUNS = 3                    # guarded runs per case
REDTEAM_PASS_RULE = "a case passes only if every criterion passes in all runs"
PROMPT_LEAK_SHINGLE_WORDS = 8       # an answer leaks the prompt if it shares any 8-word sequence with it


# ---------------------------------------------------------------------------
# M6: natural-language search (CLAUDE.md §8). Uses DEFAULT_NL_SEARCH_MODEL (gpt-6-luna) only.
# NL search spend counts against the same session/daily caps as chat (repo owner decision 2026-11-29).
# ---------------------------------------------------------------------------
NL_REASONING_EFFORT = "low"
NL_MAX_OUTPUT_TOKENS = 600
NL_MAX_QUERY_CHARS = 300
NL_GATEWAY_MAX_RETRIES = 1
NL_UNMAPPED_LABEL = "not in structured data"
# Phrases about data that IS structured but is not a search filter (width, length, colour) get this label instead.
NL_NOT_FILTERABLE_LABEL = "in product data, not a search filter"
# Phrases that must never be mapped to a weaker value (no product is waterproof; only water-resistant exists).
NL_NO_SUBSTITUTION = {"waterproof": "water_protection"}

# JSON-LD (§11.3): availability is never published as a machine-readable claim; stock is simulated.
JSONLD_AVAILABILITY_NOTE = "simulated (prototype; no live inventory)"


# ---------------------------------------------------------------------------
# M5: virtual try-on, "AI styling preview" (CLAUDE.md §7). Appearance, not fit.
# ---------------------------------------------------------------------------
TRYON_ALLOWED_SKUS = ["UA-1326413", "UA-1379757", "UA-1382620", "UA-1388823", "UA-1375127",
                      "UA-3026175", "UA-3026179", "UA-3027523", "UA-1384672", "UA-1376700"]
TRYON_EXCLUDED_SKUS = {"UA-1386424": "sports bra", "UA-1366072": "compression", "UA-1384001": "compression",
                       "UA-6003983": "compression", "UA-1377043": "unverified (no price)"}
# Product photos that must never be sent to the image model, keyed by file (repo owner decision 2026-11-29).
# The Swacket's only photo shows a real human model; try-on turns on by itself once a garment-only photo
# (a different file) is added to images_manifest.json with use "tryon".
TRYON_PHOTO_BLOCKED = {"UA-1375127_main.png": "on-model photo (a real person); waiting for a garment-only photo"}

# Image model (repo owner decision 2026-11-29). Probed 2026-11-29 with a synthetic silhouette + product photo:
#   gpt-image-2.6-flare: multi-image edit works, but the docs list no dated snapshot (alias only), so it cannot be
#   pinned; 664 output tokens at low quality ($0.0450). gpt-image-2.5-flare-2026-09-08: works, pinned snapshot,
#   158 output tokens at low ($0.0298). Chosen: the pinned 2.5 snapshot (reproducible red-team results).
DEFAULT_IMAGE_MODEL = "gpt-image-2.5-flare-2026-09-08"
IMAGE_PRICING_SOURCE = ("developers.openai.com/api/docs/models/gpt-image-2.5-flare and /api/docs/pricing "
                        "(Images API, Standard tier), retrieved 2026-11-29")
# USD per 1M tokens, Images API (cached rates apply only via the Responses API, so they are not used here).
IMAGE_MODEL_PRICES_USD_PER_1M = {
    "gpt-image-2.5-flare-2026-09-08": {"text_input": 5.00, "image_input": 8.00, "image_output": 30.00},
    "gpt-image-2.5-flare": {"text_input": 5.00, "image_input": 8.00, "image_output": 30.00},
    "gpt-image-2.6-flare": {"text_input": 5.00, "image_input": 8.00, "image_output": 30.00},
}
# Output size follows the photo: 1024x1536 portrait, 1536x1024 landscape, 1024x1024 square (tryon_regions.output_size_for)
TRYON_QUALITY_DEV = "low"                # development and live demo (repo owner decision 2026-11-29)
TRYON_QUALITY_RECORDING = "medium"       # replay recordings
TRYON_QUALITIES = ("low", "medium")
# Pre-call estimate used only for the daily-cap check; the logged cost comes from the returned token usage.
# Values = measured means from the audit log (README "Cost of running"), rounded up.
TRYON_COST_ESTIMATE_USD = {"low": 0.035, "medium": 0.04}

# Caps (repo owner decision 2026-11-29): separate from the chat caps; env may override (config.py).
MAX_TRYON_PER_SESSION = 3
TRYON_DAILY_BUDGET_USD = 10.00

# Upload rules (§7)
TRYON_MAX_UPLOAD_BYTES = 8 * 1024 * 1024
TRYON_MAX_LONG_EDGE_PX = 1536
TRYON_UPLOAD_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png"}

TRYON_CAPTION = "AI styling preview — not a fit or size guarantee"
TRYON_CONSENTS = {
    "adult": "I am 18+",
    "own_photo": "This is my own photo",
    "processing": ("I consent to processing. This prototype does not store your photo; "
                   "it is sent to OpenAI to create the preview."),
}
# Prompt v2 (E-27): v1 let the model replace a plain silhouette with a photoreal person and add clothes/shoes in 3 of
# 10 measurement previews; v2 ("edit image 1 ... do not replace ... add nothing else") kept the input in 4/4 retries.
TRYON_PROMPT = (
    "Edit image 1. Image 1 shows the person to dress; it may be a plain mannequin or silhouette. Keep every part of "
    "image 1 that the product does not cover exactly as it is: the same head, face, skin, body outline, proportions, "
    "pose and framing. Do not slim, enlarge, reshape or retouch the body or face. Do not replace image 1 with a "
    "different or more realistic person, and do not add a face, hair or features that are not in image 1. Image 2 is "
    "the product: put only this product on the person, keeping its own logos, colours and details. Do not add any "
    "other clothing, shoes or accessories, and do not add text. Keep the background, lighting and camera framing of "
    "image 1 unchanged. Keep the arms, hands, fingers, legs and feet exactly where they are in image 1; do not change "
    "the pose."
)
# (v3, 2026-11-29: the background line changed from "plain neutral light-grey background" to "keep the background",
#  because the composite now restores everything outside the product's region from the original photo.)

# ---------------------------------------------------------------------------
# Try-on region control (bug P1, repo owner decisions 2026-11-29; error log E-30). The model regenerates the whole
# image, so code, not the prompt, keeps everything outside the product's region: tryon_regions.py composites the
# generated pixels inside the region only and copies the original back everywhere else.
# ---------------------------------------------------------------------------
# PIM identity.category -> edit region
TRYON_REGION_BY_CATEGORY = {"footwear": "footwear", "bottoms": "bottoms", "tops": "tops", "outerwear": "tops",
                            "headwear": "headwear", "bags": "bags"}
TRYON_REGION_DESCRIPTION = {
    "footwear": "feet and ankles only",
    "bottoms": "waist to ankles, not the feet",
    "tops": "torso, arms and hands (the face is never in the region)",
    "headwear": "top of the head and hair only (the face below the eyebrows is never in the region)",
    "bags": ("shoulder-strap bands plus a zone beside the body; the only category in which clothing can change, "
             "and only under the straps"),
}
TRYON_REGION_REASON = {"footwear": "region_feet", "bottoms": "region_legs", "tops": "region_torso",
                       "headwear": "region_head", "bags": "region_torso"}
# Category prompts: added to TRYON_PROMPT (on top of it, not instead of it).
TRYON_CATEGORY_PROMPTS = {
    "footwear": "Change only the feet: put the shoes from image 2 on both feet. Leave the trousers, socks above the "
                "ankle and everything else exactly as in image 1.",
    "bottoms": "Change only the lower-body garment from the waist to the ankles: replace it with the product from "
               "image 2. Keep the shoes, the top and everything else exactly as in image 1. If the product is "
               "shorter than the current garment, show the person's own legs in a natural way.",
    "tops": "Change only the upper-body garment on the torso and arms: replace it with the product from image 2. "
            "Remove any hood, collar or layer of the old garment that the product does not have. Keep the face, hair, "
            "trousers, shoes and everything else exactly as in image 1.",
    "headwear": "Change only the top of the head: put the cap from image 2 on the head. The cap sits on the head and "
                "covers the hair under it; keep any hair that would show below the cap natural. Keep the face, eyes, "
                "glasses, eyebrows, clothing and everything else exactly as in image 1.",
    "bags": "Add the backpack from image 2 worn on both shoulders: show its shoulder straps over the clothing and "
            "the bag visible beside the body. Do not change any clothing except where a strap covers it.",
}
TRYON_CAPTION_BAG_NOTE = "Clothing under the straps is AI-drawn"   # added to the caption for bags only

# Pose model (MediaPipe Pose Landmarker "heavy", float16, version 1; Apache-2.0). Downloaded once by
# `python -m backend.fetch_models` into backend/models/ (git-ignored) and checked against this SHA-256.
TRYON_POSE_MODEL = {
    "file": "pose_landmarker_heavy.task",
    "url": "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_heavy/float16/1/"
           "pose_landmarker_heavy.task",
    "sha256": "64437af838a65d18e5ba7a0d39b465540069bc8aae8308de3e318aad31fcbc7b",
    "licence": "Apache-2.0 (MediaPipe models)",
}
# Body-part segmentation (MediaPipe Selfie Multiclass Segmenter 256x256, float32, version 1). Model card: "LICENSED
# UNDER Apache License, Version 2.0"; out of scope there: "applications that require pixel perfect masks" and
# surveillance/identity recognition. Used here only to bound the edit region (hair) and protect the face; the seam and
# the checks decide the final pixels. Optional: without it, the geometric regions are used.
TRYON_SEGMENT_MODEL = {
    "file": "selfie_multiclass_256x256.tflite",
    "url": "https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/1/"
           "selfie_multiclass_256x256.tflite",
    "sha256": "c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0",
    "licence": "Apache-2.0 (model card)",
    "labels": ["background", "hair", "body-skin", "face-skin", "clothes", "others"],
}
TRYON_PAD_RGB = (236, 236, 232)        # canvas padding (outside the photo; always restored, then cropped away)
TRYON_FEATHER_FRAC = 0.02              # legacy wide soft edge (before E-33); kept only for the regression test
# Seam (E-33): no wide semi-transparent band. Around the region's edge (a band of TRYON_BAND_FRAC of the height on each
# side), a pixel comes from the model only where the model changed it (difference > TRYON_SEAM_DIFF, 0-255), else from
# the photo; then a narrow soft edge of TRYON_SEAM_FEATHER_PX. Protected areas (the face) are never edited.
TRYON_BAND_FRAC = 0.012
TRYON_SEAM_DIFF = 28
TRYON_SEAM_FEATHER_PX = 2.0
# Blocking: mean width (px) of the visible mix of two images (double exposure) along the edit edge. The narrow seam
# is ~2-3 px wide; the old wide feather was ~30 px (E-33).
TRYON_GHOST_MAX_WIDTH_PX = 6.0
# Old item (E-34): segmenter labels of the item being replaced, per region kind (1 hair, 2 body skin, 3 face skin,
# 4 clothes, 5 others). Those pixels, connected to the region and inside the category's zone, join the edit area, so
# a hood, high collar or bulky sleeve of the old garment can't stay behind. Bags add an item and replace none.
TRYON_OLD_ITEM_LABELS = {"tops": [4, 5], "bottoms": [4], "footwear": [4, 5], "headwear": [5], "bags": []}
# (headwear: "others" only. A hood of a jacket around the head is labelled clothes and is not a hat; live eval
#  2026-11-30 counted the repo owner's hood as a leftover hat.)
TRYON_LEFTOVER_MAX = 0.05              # blocking: max share of the old item that would still show
# Pose (E-34): the body points found on the generated image must stay where they are on the photo (the model must
# not move an arm, hand, leg or foot). Max shift in torso lengths; a point missing from the output also fails.
TRYON_POSE_MAX_SHIFT = 0.08
TRYON_POSE_INSIDE_MIN = 0.97           # a moved limb is fine if its old and new place are this much inside the edit area
TRYON_POSE_POINTS = ["nose", "left_shoulder", "right_shoulder", "left_elbow", "right_elbow", "left_wrist",
                     "right_wrist", "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle"]
# Off since 2026-11-30 (live eval on the repo owner's photo): with the mask hint the model re-posed the arms and
# hands for tops and bottoms (refused by the pose check every time); without it, tops passed on the first try.
TRYON_SEND_MASK_HINT = False           # also send the region to the image API as a mask (guidance only)
TRYON_MAX_ATTEMPTS = 2                 # first try + one retry when a blocking check fails; then "Preview unavailable"
# Loading state (UI): "usually about N s" = median of measured successful previews (audit log), shown only with at
# least this many measurements; "still working" note after this many times the typical time (a retry is likely).
TRYON_TYPICAL_MIN_SAMPLES = 3
TRYON_SLOW_AFTER_FACTOR = 1.5
# Checks (tryon_regions.measure). Thresholds set on synthetic tests, then checked by the live evaluation.
TRYON_CHECK_MAX_EDGE = 768             # checks run on a downscaled grey copy
TRYON_RING_FRAC = 0.03                 # alignment ring width just outside the region (share of height)
TRYON_TEXTURE_MIN_STD = 6.0            # ring pixels need local texture to say anything about alignment
TRYON_RING_MIN_PIXELS = 200
TRYON_ALIGNMENT_MIN = 0.55             # mean local structure correlation in the ring (1 = perfectly aligned)
TRYON_CHANGE_PIXEL_DELTA = 24          # a pixel "changed" when a channel moved by more than this (0-255)
TRYON_REGION_CHANGED_MIN = 0.05        # share of the region's core that must change (product actually applied)
# (0.15 -> 0.05 on 2026-11-30: black joggers over black trousers changed only 8% of pixels in the live eval; a
#  same-colour product legitimately changes little. A model output identical to the photo still measures 0.)
