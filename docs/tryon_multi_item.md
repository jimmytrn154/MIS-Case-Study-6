# Design note: trying on several items at once (P3, for later)

Status: **not built.** This note records the options for when the team takes it up. Today, one preview = one product.

## What must stay true
- Only the regions of the chosen products may change. Everything else is the shopper's own pixels (region control, CLAUDE.md §7 step 9).
- Every preview is watermarked, and the fit card for **each** item is shown next to it.
- Caps and budget count real cost. The shopper sees one preview, but the audit log shows every model call.

## Option A: sequential region edits (recommended first)
Apply one product at a time, feeding each composite into the next call:
`photo → edit(region shoes) → composite → edit(region bottoms) → composite → …`

- **Pros:** reuses today's pipeline unchanged. Each step has its own region, mask hint, checks and retry, so a failure is attributable to one item. Preservation holds by construction at every step.
- **Cons:** cost and latency grow linearly (about $0.03–0.04 and 8–10 s per item at today's measurements). Small artefacts can build up at shared edges (shoes meet trouser hems; a top meets the waistband).
- **Order:** from the body outwards, and lower before upper where regions touch: footwear → bottoms → tops → outerwear → headwear → bags (straps go over the top). An item later in the order owns the shared edge.
- **Caps:** count the whole outfit as one preview for the session cap, but check the daily budget before every call (as retries do today).

## Option B: one edit call with several product images and a combined mask
Send the photo plus N product images (the edit endpoint accepts up to 16 images for GPT Image models) and the union of the regions as one mask.

- **Pros:** one call, so lower latency and possibly lower cost. The model sees the whole outfit at once, which may give more coherent layering.
- **Cons:** the mask applies to the first image only, and it is guidance, not a guarantee. The model must work out which product goes where from the prompt alone, so a wrong placement (e.g. the cap's colour on the shoes) is hard to catch automatically. One failed check means retrying everything. Cost per call grows with the input images (about 1,500 image tokens each at today's sizes).
- **Checks:** run them per region, against each region's own core. A failure in any region fails the whole preview.

## Open questions before building
1. Which combinations are allowed? For example, outerwear over a top needs the top's region to be a subset of the outerwear region.
2. Should the shopper see intermediate steps (Option A) or only the final outfit?
3. How should the cost be shown when an outfit costs 3–5× a single preview?
4. The live evaluation (`python -m backend.eval_tryon`) would need an outfit mode, comparing A and B per category pair.
