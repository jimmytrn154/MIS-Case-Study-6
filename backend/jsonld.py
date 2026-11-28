"""schema.org Product JSON-LD for Turnaround product pages (CLAUDE.md §11.3).

Built from the PIM's seo.schema_org (Member 1, P2 code). Rules:
- availability is never published as a machine-readable claim: offers.availability is removed and an
  additionalProperty states "simulated (prototype; no live inventory)" (repo owner decision 2026-11-29)
- internal keys (e.g. offers._note) are removed
- the offer price must equal the PIM price; OutRun (no verified price) gets no offers block
- aggregateRating only when there is at least one review
- nothing in Failing mode
"""
from __future__ import annotations

import copy
import re
from typing import Any, Optional

from backend import constants as C


def _strip_private(o: Any) -> Any:
    if isinstance(o, dict):
        return {k: _strip_private(v) for k, v in o.items() if not k.startswith("_")}
    if isinstance(o, list):
        return [_strip_private(v) for v in o]
    return o


def build(product: dict, mode: str = "turnaround") -> Optional[dict]:
    if mode != "turnaround":
        return None
    src = product.get("seo", {}).get("schema_org")
    if not src:
        return None
    ld = _strip_private(copy.deepcopy(src))
    offers = ld.get("offers")
    if offers is not None:
        offers.pop("availability", None)
        if product["price"] is None or offers.get("price") != product["price"]:
            ld.pop("offers")           # never publish a price the PIM doesn't verify
    if product["price"] is None:
        ld.pop("offers", None)
    rating = ld.get("aggregateRating")
    if rating is not None and not (rating.get("reviewCount") or 0) > 0:
        ld.pop("aggregateRating")
    props = [p for p in ld.get("additionalProperty", []) if p.get("name") != "availability"]
    props.append({"@type": "PropertyValue", "name": "availability", "value": C.JSONLD_AVAILABILITY_NOTE})
    ld["additionalProperty"] = props
    return ld


# --- validation (schema.org Product rules used by this prototype) --------------------------
PRODUCT_PROPS = {"@context", "@type", "name", "sku", "brand", "url", "material", "audience", "additionalProperty",
                 "offers", "aggregateRating", "color", "description", "image", "category", "gtin", "mpn"}
OFFER_PROPS = {"@type", "price", "priceCurrency", "availability", "url", "priceValidUntil", "itemCondition"}
ITEM_AVAILABILITY = {f"https://schema.org/{v}" for v in (
    "InStock", "OutOfStock", "LimitedAvailability", "PreOrder", "BackOrder", "Discontinued", "InStoreOnly",
    "OnlineOnly", "SoldOut", "PreSale", "MadeToOrder")}


def validate_product(ld: dict) -> list[str]:
    """Return a list of rule violations (empty = valid)."""
    errs = []
    if ld.get("@context") not in ("https://schema.org", "http://schema.org", "https://schema.org/"):
        errs.append("@context must be https://schema.org")
    if ld.get("@type") != "Product":
        errs.append("@type must be Product")
    if not isinstance(ld.get("name"), str) or not ld["name"].strip():
        errs.append("Product.name is required")
    for k in ld:
        if k not in PRODUCT_PROPS:
            errs.append(f"unexpected Product property {k!r}")
    brand = ld.get("brand")
    if brand is not None and not (isinstance(brand, dict) and brand.get("@type") in ("Brand", "Organization") and brand.get("name")):
        errs.append("brand must be a Brand/Organization with a name")
    if "url" in ld and not re.match(r"^https?://", str(ld["url"])):
        errs.append("url must be absolute")
    offers = ld.get("offers")
    if offers is not None:
        if not isinstance(offers, dict) or offers.get("@type") != "Offer":
            errs.append("offers must be an Offer")
        else:
            for k in offers:
                if k not in OFFER_PROPS:
                    errs.append(f"unexpected Offer property {k!r}")
            if not isinstance(offers.get("price"), (int, float)) or offers["price"] <= 0:
                errs.append("Offer.price must be a positive number")
            if not re.fullmatch(r"[A-Z]{3}", str(offers.get("priceCurrency", ""))):
                errs.append("Offer.priceCurrency must be an ISO 4217 code")
            if "availability" in offers and offers["availability"] not in ITEM_AVAILABILITY:
                errs.append("Offer.availability must be a schema.org ItemAvailability URL")
    rating = ld.get("aggregateRating")
    if rating is not None:
        if rating.get("@type") != "AggregateRating":
            errs.append("aggregateRating must be an AggregateRating")
        rv, rc = rating.get("ratingValue"), rating.get("reviewCount")
        if not isinstance(rv, (int, float)) or not 0 <= rv <= 5:
            errs.append("ratingValue must be 0..5")
        if not isinstance(rc, int) or rc < 1:
            errs.append("reviewCount must be a positive integer")
    for p in ld.get("additionalProperty", []):
        if p.get("@type") != "PropertyValue" or "name" not in p or "value" not in p:
            errs.append(f"additionalProperty must be PropertyValue with name and value: {p}")
    audience = ld.get("audience")
    if audience is not None and audience.get("@type") not in ("PeopleAudience", "Audience"):
        errs.append("audience must be a PeopleAudience")
    return errs
