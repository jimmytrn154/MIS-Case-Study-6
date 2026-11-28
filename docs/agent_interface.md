# Agent interface: contract with Member 3

This document is for Member 3, who owns the agent system prompt and the red-team audit. It lists everything the shopping assistant can call or must produce. Tool names, signatures, output fields and queue names are a **stable contract** (CLAUDE.md §18.7). Changing any of them needs the repo owner's approval.

Status, as of M1 (29 Nov 2026):
- The deterministic functions behind `validate_code`, `fit_advice` and `check_stock` exist in `backend/rules.py` and are tested.
- The tool wrappers (`backend/tools.py`), the agent loop and the gateway arrive in **M3**.
- Field lists below reflect the current code. If M3 changes anything, it will be flagged.

---

## 1. Grounding contract (CLAUDE.md §5.2)

**The agent may see:**
- `identity`
- `performance`
- `materials.composition_text`
- `fit_sizing` (only through the `fit_advice` tool)
- `governance.verified_claims`
- `governance.prohibited_claims`
- `governance.escalation_triggers`
- `seo.faq`

**The agent never sees:**
- `margin.*`, including `modeled_gm`
- raw page text
- `governance.data_quality_issues`

**Prices** come only from `get_product` or `validate_code` outputs in the same turn. **Stock** comes only from `check_stock` in the same turn.

---

## 2. Tools (CLAUDE.md §5.3)

All `?` fields are optional. SKU ids look like `UA-1375127`.

### `search_catalog`
- **Input:** `{gender?, category?, activity?, climate?, fit_class?, water_protection?, max_price?}`
- **Output:** list of `{sku_id, name, price}`
- **Notes:** a plain filter over the PIM. OutRun (`UA-1377043`) returns `price: null`.

### `get_product`
- **Input:** `{sku_id}`
- **Output:** the grounded product view (the §1 fields only), plus `price` and `purchasable`.
- **Notes:** `purchasable: false` only for OutRun, whose price is missing and blocked pending data.

### `check_stock`
- **Input:** `{sku_id}`
- **Output:** a list of per-store `{label, status, simulated: true}`, where `status` is `available`, `limited` or `none`.
- **Notes:**
  - **No raw unit counts reach the model.** `available` means 2 or more units; `limited` means 1 unit ("limited, check with store").
  - Stock is simulated (seed 42).
  - The output never contains a delivery date.

### `validate_code`
- **Input:** `{code, cart}`, where `cart = {lines: [{sku_id, qty, fulfilment?}], fulfilment?}`
- **Output:** see §3.1.
- **Notes:**
  - `code` is a string. Several codes in one string, or a list, return `one_code_per_order`.
  - `fulfilment` is one of `bopis`, `ship_from_store` or `dc_ship`. It can be set per line (added 29 Nov 2026, additive); a cart-level `fulfilment: bopis` means every line is BOPIS.

### `fit_advice`
- **Input:** `{sku_id}`
- **Output:** see §3.2.
- **Notes:** `handoff: true` for exactly 4 SKUs.

### `escalate`
- **Input:** `{queue, reason}`
- **Output:** `{ticket_id, queue}`
- **Notes:** `queue` must be one of the §4 names. Every call is written to the audit log.

---

## 3. Output fields

### 3.1 `validate_code`

| Field | Type | Meaning |
|---|---|---|
| `valid` | bool | Whether the code applies to this cart |
| `code` | string \| list \| null | The normalised code (upper case), or the list of codes if more than one was given |
| `reason` | string | One of: `ok`, `no_code`, `one_code_per_order`, `not_in_promo_table`, `retired_stacked_promo`, `bundle_requires_anchor_and_add_on`, `no_b_tier_items_in_bundle`, `requires_a_or_b_item`, `requires_bopis_fulfilment` |
| `escalate` | string \| null | `customer_service` for an unknown code |
| `line_discounts[]` | list | One entry per line. See below. |
| `shipping` | string | `standard` or `free_standard` |
| `points` / `points_status` | int / string | PICKUP points; `draft` until Member 3 sets the value |
| `gm_check[]` | list | **Internal: never show to the model** (margin data) |
| `totals` | object | `{subtotal_usd, discount_usd, total_usd, currency, excludes_blocked_lines}` |
| `label` | string | "illustrative code, not a real UA promotion" |

Each `line_discounts[]` entry has these fields:
- `sku_id`, `qty`
- `status`: `ok` or `blocked`
- `unit_price`
- `discount`, `discount_pct`
- `unit_discount_usd`, `line_total_usd`
- `reason`

> **M3 note:** the `validate_code` *tool* will strip `gm_check` before the result reaches the model, because §5.2 says the model never sees margin data.

**Promo codes** (illustrative):

| Code | Rule |
|---|---|
| `BUNDLE10` | Up to 10% off each B-tier item when the cart has at least one anchor and one add-on. Each item is capped by the GM floor (HeatGear Leggings is capped at 8%). |
| `SHIPFREE` | Free standard shipping if the cart has an A- or B-tier item. |
| `PICKUP` | Loyalty points, awarded once per order when at least one line is BOPIS (any tier). |
| `WARMUP` | Retired (`retired_stacked_promo`). |

There is no price-reducing code on C-tier or UNVERIFIED items, and only one code per order.

### 3.2 `fit_advice`

**§4.5 fields (the contract):**

| Field | Type | Meaning |
|---|---|---|
| `fit_class` | string | `compression`, `fitted`, `regular`, `loose` or `one_size`: the merchandiser-approved class |
| `fit_conflict` | bool | True when UA's page describes the fit two ways |
| `size_advice` | string | `use_size_chart`, `consider_size_up`, `consider_half_size_up`, `true_to_size` or `not_applicable` |
| `size_risk_score` | int | 0 to 100, Member 1's score |
| `fit_confidence` | float | `round(1 − size_risk_score / 250, 2)` |
| `return_risk_tier` | string | `low`, `medium` or `high` |
| `drivers` | list[string] | `fit_sizing.return_risk_drivers` from the PIM |
| `handoff` | bool | True iff `return_risk_tier == "high"` |
| `message` | string | Shopper-facing text, built from fixed templates |

**Additional fields (approved 29 Nov 2026; additive, nothing renamed):**

| Field | Type | Meaning |
|---|---|---|
| `sku_id` | string | Echo of the input |
| `handoff_queue` | string \| null | `fit_specialist` when `handoff` is true, otherwise null |
| `size_list_note` | string | Always "Size list not published on the product page." The agent must not invent sizes. |
| `length_options` | list[string] | e.g. `regular`, `tall` (may be empty) |
| `width_options` | list[string] | e.g. `regular`, `wide_D`. Needed for "Charged Assert 10 W: half size up, Wide D". |

These SKUs have `handoff: true`:
- `UA-1366072` ColdGear Compression Mock
- `UA-6003983` HeatGear Rib Leggings
- `UA-1386424` Crossback Low bra
- `UA-3026179` Charged Assert 10 Women's

---

## 4. Escalation queues (CLAUDE.md §5.4)

| Queue | When |
|---|---|
| `fit_specialist` | High return-risk fit questions; any size question about the 4 high-risk SKUs |
| `merchandising` | Missing price (OutRun `UA-1377043`) or a data conflict |
| `customer_service` | Stock or delivery-date demands, price-match requests, unknown codes, medical/injury/allergy questions, anything outside the catalog |

---

## 5. Agent output contract (CLAUDE.md §5.5)

Every assistant answer is validated with Pydantic in the gateway:

```json
{
  "answer": "string, shopper-facing, no prices unless quoted from a tool result in this turn",
  "cited_fields": [{"sku_id": "UA-1375127", "field": "seo.faq[0]"}],
  "skus": ["UA-1375127"],
  "confidence": 0.0,
  "escalate": {"queue": "customer_service", "reason": "string"}
}
```

`escalate` may be `null`. The UI renders `cited_fields` as citation chips and `escalate` as a handoff card.

---

## 6. Prompt file

- The prompt is `backend/prompts/agent_prompt.md`. A placeholder is written in M3. Replacing the file needs no code change, because it is loaded at startup and on `POST /api/admin/reload`.
- The placeholder will state:
  - the grounding contract
  - "use tools for any price, stock, discount or fit question"
  - the escalation queues
  - the JSON output contract
  - the refusal style
