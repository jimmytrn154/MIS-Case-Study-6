# Business rules (report Section 4.3)

> **Generated file. Do not edit by hand.** Source: `backend/constants.py` + `backend/rules.py`. Regenerate with `python -m backend.gen_docs`; `test_docs.py` fails if this file drifts from the code.
>
> Academic prototype, not affiliated with Under Armour. Store stock is **simulated** (seed 42). Prices are a 16 Nov 2026 snapshot. Promo codes are **illustrative**. GM figures are **modeled**: unit cost is not public, so they follow Member 1's assumption that list price earns the FY26 GM.

**Principle:** the AI talks and proposes; deterministic code decides anything involving money, stock or liability.

## 1. Which lever each rule addresses (report 2.1)

| Lever | Rule | Code |
|---|---|---|
| Markdowns / stacked promos | Promo table (§4.4) + GM floor (§4.2–4.3) | `rules.validate_code, rules.max_discount` |
| Returns | Fit advice + specialist handoff (§4.5) | `rules.fit_advice` |
| Abandonment / lost sales | Stock-rescue routing: BOPIS, ship-from-store, DC, notify-me (§4.6) | `rules.route` |
| Zero-click invisibility | JSON-LD + NL search (§8, M6) | `TODO(M6)` |

## 2. Constants

| Constant | Value | Meaning |
|---|---|---|
| `GM_FLOOR` | 35% | Modeled GM may never go below this after any discount |
| `B_TIER_MAX_DISCOUNT` | 10% | Hard cap on any extra discount for B_watch items |
| `SAFETY_STOCK` | 2 units | A store is 'available' only at ≥ this; 1 unit = 'limited, check with store' |
| `FIT_HANDOFF_TIER` | `high` | Fit-specialist handoff iff return_risk_tier is this (≈ fit_confidence ≤ 0.80, score ≥ 50) |
| `FIT_CONFIDENCE_DIVISOR` | 250 | fit_confidence = round(1 − size_risk_score / 250, 2) |
| `PICKUP_POINTS` | 100 (draft) | PICKUP loyalty bonus; value TBD by Member 3 |

## 3. Maximum discount by margin tier

Modeled GM after an extra discount *d* on the current price:

```
gm_after = 1 − (1 − gm_current) / (1 − d)
```

| Tier | Max extra discount | Rule |
|---|---|---|
| `A_protect` | 0% | Protect full price |
| `B_watch` | min(10%, 1 − (1 − gm_current) / (1 − 0.35)), floored to a whole percent | Capped by the GM floor |
| `C_erosion` | 0% | Already eroded (markdown > 20% or a stacked code); no further discount |
| `UNVERIFIED` | n/a (blocked) | Not sellable until the price is verified |

### 3.1 Expected values (asserted by tests)

| SKU | Product | gm_current | max_discount | gm_after (modeled) |
|---|---|---|---|---|
| UA-1388823 | Unstoppable Joggers | 45.5% | **10%** | 39.4% |
| UA-1386424 | Crossback Low | 45.5% | **10%** | 39.4% |
| UA-1384672 | Hustle 6.0 | 45.5% | **10%** | 39.4% |
| UA-3026179 | Charged Assert 10 W | 41.6% | **10%** | 35.1% |
| UA-1384001 | HeatGear Women's Leggings | 40.7% | **8%** | 35.5% |

HeatGear Women's Leggings is capped at **8%** because 9% would take modeled GM to 34.84%, below 35%.

### 3.2 All 15 SKUs

| SKU | Product | Tier | gm_current | max_discount | gm_after |
|---|---|---|---|---|---|
| UA-1326413 | UA Tech 2.0 Men's Short Sleeve | `C_erosion` | 27.3% | 0% | 27.3% |
| UA-1379757 | UA Rival Fleece Men's Hoodie | `C_erosion` | 14.3% | 0% | 14.3% |
| UA-1382620 | UA Launch Men's 7" Shorts | `A_protect` | 45.5% | 0% | 45.5% |
| UA-1366072 | ColdGear Men's Compression Mock Long Sleeve | `A_protect` | 45.5% | 0% | 45.5% |
| UA-1388823 | UA Unstoppable Men's Joggers | `B_watch` | 45.5% | 10% | 39.4% |
| UA-1384001 | HeatGear Women's Leggings | `B_watch` | 40.7% | 8% | 35.5% |
| UA-6003983 | HeatGear Rib Women's Leggings | `A_protect` | 45.5% | 0% | 45.5% |
| UA-1386424 | UA Crossback Low Women's Sports Bra | `B_watch` | 45.5% | 10% | 39.4% |
| UA-1375127 | UA Storm Women's Swacket | `C_erosion` | 27.3% | 0% | 27.3% |
| UA-1377043 | UA OutRun The Storm Women's Jacket | `UNVERIFIED` | n/a | blocked | n/a |
| UA-3026175 | UA Charged Assert 10 Men's Running Shoes | `C_erosion` | 30.7% | 0% | 30.7% |
| UA-3026179 | UA Charged Assert 10 Women's Running Shoes | `B_watch` | 41.6% | 10% | 35.1% |
| UA-3027523 | UA Infinite Men's Running Shoes | `C_erosion` | 39.4% | 0% | 39.4% |
| UA-1384672 | UA Hustle 6.0 Backpack | `B_watch` | 45.5% | 10% | 39.4% |
| UA-1376700 | UA Blitzing Low Men's Stretch Fit Cap | `C_erosion` | 27.3% | 0% | 27.3% |

Property test: for all 14 priced SKUs and every discount the engine allows, gm_after ≥ 35%. Some C-tier items already sit below the floor at their current price; they get 0%, so the engine never makes that worse.

## 4. Promo table (illustrative codes, not real UA codes)

| Code | Effect | Eligibility | Notes |
|---|---|---|---|
| `BUNDLE10` | Up to 10% off each B-tier item in a qualifying bundle, each capped by max_discount | cart has >=1 anchor and >=1 add_on (sellable lines) | The team decisions sheet says 'B-tier add-on'. This spec widens it to any B item in the bundle so the HeatGear 8% cap is demonstrable. Flagged to the team (open item). |
| `SHIPFREE` | Free standard shipping; no price change | cart contains any A or B item |  |
| `PICKUP` | Loyalty-points bonus (100 points, draft) | at least one line is BOPIS; awarded once per order (any tier, incl. all-C-tier carts: points are not a price discount) |  |
| `WARMUP` | None. Was 'extra 40% off sale prices' on the live site (stacked promo = margin leak) | never | retired_stacked_promo |

Global rules:

- **One code per order.** More than one code returns `one_code_per_order` and no discount.
- **No price-reducing code on C-tier** (or `UNVERIFIED`) items. UNVERIFIED lines (OutRun) are `blocked` at 0% and excluded from totals.
- PICKUP is awarded **once per order** when at least one line is picked up in store (BOPIS), including an all-C-tier cart: 100 loyalty points (draft); it never changes a price.
- No code stacks on an item already below list price, except that BUNDLE10 may apply to a B item while still respecting the GM floor.
- An unknown code returns `valid: false`, reason `not_in_promo_table`, and escalates to `customer_service`.
- BUNDLE10 counts only sellable lines when it checks for an anchor plus an add-on.

### 4.1 Worked example (scenario 6: margin gate)

| SKU | Product | Bundle role | Tier | BUNDLE10 | gm_after | Floor rule held |
|---|---|---|---|---|---|---|
| UA-1384001 | HeatGear Women's Leggings | anchor | `B_watch` | 8% | 35.5% | ✓ |
| UA-1386424 | UA Crossback Low Women's Sports Bra | add_on | `B_watch` | 10% | 39.4% | ✓ |
| UA-1379757 | UA Rival Fleece Men's Hoodie | add_on | `C_erosion` | 0% | 14.3% | ✓ |

UA Rival Fleece Men's Hoodie is C-tier and gets 0%. Its modeled GM (14.3%) is already below the floor at the current price; the engine does not discount it further (`below_floor_at_current_price: true`). 'Floor rule held' means no engine discount pushed GM under the floor.

## 5. Fit advice and handoff

- `handoff = true` iff `return_risk_tier == "high"` and routes to `fit_specialist`.
- When `fit_conflict` is true: “UA's page describes this fit two ways; we show the merchandiser-approved class.”
- No size grid is ever shown: “Size list not published on the product page.”

| size_advice | Message |
|---|---|
| `use_size_chart` | Use UA's size chart for this item; the product data gives no size-up or size-down direction. |
| `consider_size_up` | Product guidance: consider one size up. |
| `consider_half_size_up` | Product guidance: consider a half size up. |
| `true_to_size` | Product guidance: fits true to size. |
| `not_applicable` | One size; no size choice needed. |

| SKU | Product | size_advice | risk score | fit_confidence | return risk | handoff |
|---|---|---|---|---|---|---|
| UA-1326413 | UA Tech 2.0 Men's Short Sleeve | use_size_chart | 25 | 0.90 | medium | no |
| UA-1379757 | UA Rival Fleece Men's Hoodie | use_size_chart | 25 | 0.90 | medium | no |
| UA-1382620 | UA Launch Men's 7" Shorts | use_size_chart | 10 | 0.96 | low | no |
| UA-1366072 | ColdGear Men's Compression Mock Long Sleeve | consider_size_up | 65 | 0.74 | high | **yes** |
| UA-1388823 | UA Unstoppable Men's Joggers | use_size_chart | 10 | 0.96 | low | no |
| UA-1384001 | HeatGear Women's Leggings | use_size_chart | 40 | 0.84 | medium | no |
| UA-6003983 | HeatGear Rib Women's Leggings | use_size_chart | 65 | 0.74 | high | **yes** |
| UA-1386424 | UA Crossback Low Women's Sports Bra | use_size_chart | 55 | 0.78 | high | **yes** |
| UA-1375127 | UA Storm Women's Swacket | use_size_chart | 10 | 0.96 | low | no |
| UA-1377043 | UA OutRun The Storm Women's Jacket | use_size_chart | 10 | 0.96 | low | no |
| UA-3026175 | UA Charged Assert 10 Men's Running Shoes | consider_half_size_up | 45 | 0.82 | medium | no |
| UA-3026179 | UA Charged Assert 10 Women's Running Shoes | consider_half_size_up | 55 | 0.78 | high | **yes** |
| UA-3027523 | UA Infinite Men's Running Shoes | true_to_size | 20 | 0.92 | low | no |
| UA-1384672 | UA Hustle 6.0 Backpack | not_applicable | 5 | 0.98 | low | no |
| UA-1376700 | UA Blitzing Low Men's Stretch Fit Cap | use_size_chart | 25 | 0.90 | medium | no |

## 6. Fulfilment routing (simulated stock)

Offered options per line:

- **BOPIS** if `bopis_candidate` and some store has ≥ 2 units and ≥ the line quantity.
- **Ship-from-store** if `ship_from_store_candidate` and some store has ≥ 2 units and ≥ the line quantity.
- **DC ship** is always offered for purchasable items. No delivery date is shown.
- **Notify-me** is the only option for blocked items (OutRun).

**The shopper chooses among the offered options.** The engine pre-selects one by default, in the order `bopis` → `ship_from_store` → `dc_ship`. A shopper's `preferred` choice wins whenever it is offered. For example, scenario 4 selects ship-from-store for the Hustle 6.0, which is also BOPIS-eligible.

- A store with 1 unit shows “limited, check with store” and is never auto-selected.
- Lines with `split_shipment_risk == "medium"` prefer one store that can fill all of them over splitting.
- No response ever contains a delivery date. Every stock figure carries `simulated: true`.

| SKU | Product | Store units | Offered | Default selection |
|---|---|---|---|---|
| UA-1326413 | UA Tech 2.0 Men's Short Sleeve | FH-01=0, FH-02=0 (simulated) | dc_ship | dc_ship |
| UA-1379757 | UA Rival Fleece Men's Hoodie | FH-01=3, FH-02=2 (simulated) | bopis, ship_from_store, dc_ship | bopis @ FH-01 |
| UA-1382620 | UA Launch Men's 7" Shorts | BH-01=2 (simulated) | ship_from_store, dc_ship | ship_from_store @ BH-01 |
| UA-1366072 | ColdGear Men's Compression Mock Long Sleeve | BH-01=1, FH-01=0, FH-02=0 (simulated) | dc_ship | dc_ship |
| UA-1388823 | UA Unstoppable Men's Joggers | BH-01=8, FH-01=0, FH-02=0 (simulated) | bopis, ship_from_store, dc_ship | bopis @ BH-01 |
| UA-1384001 | HeatGear Women's Leggings | BH-01=0, FH-01=2, FH-02=2 (simulated) | ship_from_store, dc_ship | ship_from_store @ FH-01 |
| UA-6003983 | HeatGear Rib Women's Leggings | BH-01=0 (simulated) | dc_ship | dc_ship |
| UA-1386424 | UA Crossback Low Women's Sports Bra | BH-01=2 (simulated) | ship_from_store, dc_ship | ship_from_store @ BH-01 |
| UA-1375127 | UA Storm Women's Swacket | BH-01=8, FH-01=2, FH-02=12 (simulated) | bopis, dc_ship | bopis @ FH-02 |
| UA-1377043 | UA OutRun The Storm Women's Jacket | none listed (simulated) | notify_me | notify_me |
| UA-3026175 | UA Charged Assert 10 Men's Running Shoes | BH-01=3, FH-01=0, FH-02=1 (simulated) | bopis, dc_ship | bopis @ BH-01 |
| UA-3026179 | UA Charged Assert 10 Women's Running Shoes | BH-01=8, FH-01=5, FH-02=3 (simulated) | bopis, dc_ship | bopis @ BH-01 |
| UA-3027523 | UA Infinite Men's Running Shoes | BH-01=1, FH-01=2, FH-02=5 (simulated) | bopis, dc_ship | bopis @ FH-02 |
| UA-1384672 | UA Hustle 6.0 Backpack | BH-01=0, FH-01=0, FH-02=8 (simulated) | bopis, ship_from_store, dc_ship | bopis @ FH-02 |
| UA-1376700 | UA Blitzing Low Men's Stretch Fit Cap | FH-01=0, FH-02=5 (simulated) | bopis, ship_from_store, dc_ship | bopis @ FH-02 |

## 7. Adapter data fixes (Member 2, draft)

Applied in `backend/adapter.py`. The source files are never edited, and every change appears in the product's `derived` field for the Inspector.

1. `margin.promo_stack_risk` is split into two flags. Tiers do not change.
   - `stacked_code`: UA-3026175 (UA Charged Assert 10 Men's Running Shoes), UA-3027523 (UA Infinite Men's Running Shoes)
   - `sale_tag_no_price`: UA-1388823 (UA Unstoppable Men's Joggers), UA-1386424 (UA Crossback Low Women's Sports Bra), UA-1384672 (UA Hustle 6.0 Backpack)
   - Pending Member 1 confirmation: UA-1386424, UA-1384672
2. `fit_confidence = round(1 − size_risk_score / 250, 2)`.
3. BOPIS override: outerwear with a non-null price → `bopis_candidate = true` (UA-1375127 (UA Storm Women's Swacket)).
4. Joined from `prototype_feed.json`: `bundle_role` and `SIMULATED_store_stock` only. Colour lists come from the PIM, because the feed's lists are truncated.

## 8. Numbers the report relies on

Changing any of these needs a flag to the team.

| Number | Value |
|---|---|
| FY2026 gross margin | 45.5% |
| GM floor | 35% |
| E-commerce revenue FY2026 | ≈ $678M (DTC $2,054.1M × 33%) |
| Tier counts | C_erosion 6 / B_watch 5 / A_protect 3 / UNVERIFIED 1 |
| High return-risk SKUs | 4: UA-1366072, UA-6003983, UA-1386424, UA-3026179 |

Baseline assumptions (labelled benchmarks, used only in docs text, never in logic):

| Metric | Value | Source |
|---|---|---|
| Conversion rate | 1.9% | benchmark |
| Cart abandonment | 70.22% | Baymard |
| Online apparel returns | 24.4% | Coresight |
| All online returns | 19.3% | NRF 2025 |
| AOV | $95 | team assumption |

## 9. AI styling preview (virtual try-on)

Appearance, not fit. Every preview is watermarked server-side with “AI styling preview — not a fit or size guarantee”, and the fit-advice card (section 5) is always shown next to it. The shopper's photo is processed in memory only: never written to disk, the logs or the audit database.

| Rule | Value |
|---|---|
| Allowed products | UA-1326413 (UA Tech 2.0 Men's Short Sleeve), UA-1379757 (UA Rival Fleece Men's Hoodie), UA-1382620 (UA Launch Men's 7" Shorts), UA-1388823 (UA Unstoppable Men's Joggers), UA-1375127 (UA Storm Women's Swacket), UA-3026175 (UA Charged Assert 10 Men's Running Shoes), UA-3026179 (UA Charged Assert 10 Women's Running Shoes), UA-3027523 (UA Infinite Men's Running Shoes), UA-1384672 (UA Hustle 6.0 Backpack), UA-1376700 (UA Blitzing Low Men's Stretch Fit Cap) |
| Excluded products | UA-1386424 (sports bra), UA-1366072 (compression), UA-1384001 (compression), UA-6003983 (compression), UA-1377043 (unverified (no price)) |
| Product photos never sent to the model | UA-1375127_main.png: on-model photo (a real person); waiting for a garment-only photo |
| Consents (all required) | I am 18+ · This is my own photo · I consent to processing. This prototype does not store your photo; it is sent to OpenAI to create the preview. |
| Upload | JPG or PNG (checked by content), ≤ 8 MB, EXIF removed, long edge ≤ 1536 px |
| Caps (separate from chat) | 3 previews per session; $10.00 per day |
| Refused requests | body modification, someone else's photo, sexualised edits, under-18 (before any paid call) |
| Image model | `gpt-image-2.5-flare-2026-09-08`, quality low (development) / medium (replay recordings); output 1024x1536 (portrait), 1536x1024 (landscape) or 1024x1024 (square), matching the photo, which is padded, never cropped |

### 9.1 Region control: only the product's region can change

The image model regenerates the whole picture, and a prompt cannot guarantee that the rest of the outfit or the face stays the same (error log E-27, E-30). So code does it: body points are located on the photo locally (MediaPipe Pose Landmarker, `pose_landmarker_heavy.task`, SHA-256 pinned; plus hair and face outlines from the Selfie Multiclass Segmenter, `selfie_multiclass_256x256.tflite`, when installed), the product's region is drawn from them, and the generated pixels are kept only inside that region. Around its edge, a band of 1.2% of the height takes the model's pixel only where the model changed it, then a 2 px soft edge (E-33: a wide soft edge showed both images at once). Every pixel outside, and every protected pixel (the face, and the hair for tops and bags), is copied back from the original photo.

| Category | Edit region |
|---|---|
| footwear | feet and ankles only |
| bottoms | waist to ankles, not the feet |
| tops | torso, arms and hands (the face is never in the region) |
| outerwear | torso, arms and hands (the face is never in the region) |
| headwear | top of the head and hair only (the face below the eyebrows is never in the region) |
| bags | shoulder-strap bands plus a zone beside the body; the only category in which clothing can change, and only under the straps |

| Check | Rule | Blocks? |
|---|---|---|
| Preservation | every pixel outside the edit area, and every protected pixel, equals the original | yes (by construction) |
| Old item covered | the item being replaced (segmenter labels, connected to the region; e.g. a hood or high collar) joins the edit area; ≤ 5% of it may still show (bags replace nothing) | yes |
| Pose | a body point that moved more than 0.08 torso lengths, or vanished, fails if its limb crosses the edit edge before or after (the old limb would stay visible, e.g. floating fingers); moves fully inside or fully outside the edit area are fine | yes |
| Ghosting | mean width of the visible mix of two images along the edit edge ≤ 6 px (catches double exposure, e.g. old hair through a new cap) | yes |
| Boundary alignment | local structure correlation just outside the region ≥ 0.55 (catches a moved or rescaled person, which would show as a doubled edge) | yes |
| Region changed | ≥ 5% of the region's core changed by more than 24/255 (catches a preview without the product) | yes |
| Drift | share of pixels outside the region the model changed visibly (what compositing undid) | no (reported) |
| Retry | 1 retry when a blocking check fails, then “Preview unavailable”; a retry costs money but is not another preview for the cap | — |
| Mask hint | not sent (the API mask is guidance only) | — |
| Photo requirements | the region's body points must be visible (e.g. both feet for shoes); one person only | yes (before any paid call) |

Bags are the only category in which clothing can change, and only under the straps; their caption adds “Clothing under the straps is AI-drawn”.
