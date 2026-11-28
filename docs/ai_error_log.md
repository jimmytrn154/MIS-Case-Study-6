# AI error log (report appendix)

This log records errors made by the coding agent (Claude Code) or by the app's AI that a test, a guard or a human review caught. The format follows CLAUDE.md §17.

## E-1 · 2026-11-29 · rules.py (`validate_code` → `gm_check`)
- **What the AI produced:** a per-line GM check that set `ok = gm_after >= GM_FLOOR`. In the scenario 6 bundle, the C-tier Rival Fleece Hoodie got 0% off, but its check came out `ok: false`, because its modeled GM is 14.3% at the current price. The Inspector would have shown a red GM-floor failure on a line the engine never discounted.
- **Why it was wrong:** the GM-floor rule (§4.1–4.3) is about the engine's discounts: "modeled GM may never go below this *after any discount*." A C-tier item that was already eroded by past markdowns is Member 1's diagnosis, not a breach by the rules engine. Mixing the two would have misled report Section 4.3 and the demo.
- **How it was caught:** test `test_bundle10_scenario6_heatgear_8_crossback_10_rival_0` (`assert all(g["ok"] ...)`) failed on the first run.
- **Correction:** `ok` now means "no engine discount pushed GM under the floor" (`d == 0 or gm_after >= floor`). A separate field, `below_floor_at_current_price`, keeps the erosion visible. A new test checks that `ok` is true on every line for every code across all sellable SKUs.

## E-2 · 2026-11-29 · gen_docs.py (`docs/business_rules.md`)
- **What the AI produced:** two prose sentences in the generated doc with hardcoded numbers: "a 9% discount would take modeled GM below 35%" and "Rival Hoodie … (14.3%)".
- **Why it was wrong:** §4.7 and §18.3 say every business number comes from `constants.py` and the rules, so the doc and the code cannot drift. A hardcoded figure in generated prose would have survived a data or constant change without warning, and the drift test would not have caught it, because it compares against the same hardcoded string.
- **How it was caught:** human-style review of the generated file by the coding agent before showing it to the repo owner.
- **Correction:** both sentences are now computed from `rules.max_discount`, `rules.gm_after` and the `gm_check` output. The 9% case is printed with its computed value, 34.84%, and `test_one_more_percent_would_break_floor_for_heatgear` asserts it.

## E-3 · 2026-11-29 · gen_docs.py (tier and routing descriptions)
- **What the AI produced:**
  - The C_erosion tier was described as "Already eroded by markdowns."
  - The ship-from-store rule was printed without the "≥ line quantity" condition that the code applies.
- **Why it was wrong:**
  - Member 1's `margin.tier_rule` defines C as "markdown >20% **or a stacked promo code**." UA Infinite (UA-3027523) is C with only a 10% markdown, because of a stacked code. The doc misstated the source data's rule.
  - The doc described ship-from-store eligibility differently from what `rules.route` does.
- **How it was caught:** a review of the generated doc against `pim_enriched.json` `tier_rule` and `rules._fillable`.
- **Correction:** the tier text now reads "markdown > 20% or a stacked code," and both store options state the quantity condition.

## E-4 · 2026-11-29 · repo scaffold (M0 commit)
- **What the AI produced:** a staged M0 commit that included `frontend/tsconfig.tsbuildinfo`, a TypeScript build artifact.
- **Why it was wrong:** build outputs don't belong in git (§18.8 calls for small, reviewable commits). The file changes on every build, which adds noise to diffs.
- **How it was caught:** the coding agent reviewed `git status` before committing.
- **Correction:** the file was unstaged and deleted, and `*.tsbuildinfo` was added to `.gitignore` before the M0 commit.

## E-5 · 2026-11-29 · frontend (Inspector glossary, fit badge, scenario tooltip)
- **What the AI produced:** business numbers written directly into frontend code, three times during M2:
  - the Inspector rule glossary said "B capped by 10% and the 35% modeled-GM floor" and "extra 40%"
  - the fit-confidence badge coloured itself with thresholds `c <= 0.8` and `c < 0.9`
  - the scenario 6 tooltip read "HeatGear capped 8%, Crossback 10%, Rival 0%"
- **Why it was wrong:** CLAUDE.md §18.3 says all business numbers live in `constants.py`, and the UI reads them from the backend. If the GM floor or the B-tier cap changed, the frontend text would silently disagree with the rules engine. The 0.8 threshold also duplicated `FIT_HANDOFF_CONFIDENCE_EQUIV`, which is documented as an equivalence, not a rule.
- **How it was caught:**
  - the coding agent caught the first two in self-review while writing the components
  - the third was found by a grep over `frontend/src` before the M2 commit
- **Correction:**
  - the glossary now describes rules in words only
  - the badge tone now follows the backend's `return_risk_tier`
  - the tooltip text no longer contains numbers
  - new guard test `test_frontend_no_business_numbers.py` fails on any percentage or `0.x` decimal written into frontend source

## E-6 · 2026-11-29 · frontend Failing product page (React state reuse)
- **What the AI produced:** a Failing-mode product page whose "Show More" colour state carried over from the previous product. Going from ColdGear Mock (scenario 1, colours collapsed) to Charged Assert 10 W (scenario 2) left that product's single colour hidden behind "Show More". This also hid its "(Out of Stock)" marker, which Section 3.3 names for that SKU (F1).
- **Why it was wrong:**
  - Failing mode must reproduce exactly what Section 1.3 / 3.3 observed per SKU
  - this page invented a truncation that the live page did not have (`color_list_complete = true`)
  - it also suppressed a friction that the source documents
- **How it was caught:** the Playwright walkthrough of scenario 2 in Failing mode. The screenshot showed "Show More" on a one-colour product.
- **Correction:** product views are now keyed by `sku_id` (`<FailingProduct key={sku}>`), so per-product UI state resets on navigation. The page was re-verified to show "Black / White (Out of Stock)".
