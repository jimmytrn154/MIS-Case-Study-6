"""JSON-LD (§11.3): schema.org Product validity, simulated availability, no Failing-mode markup."""
import pytest

from backend import constants as C
from backend import jsonld


def test_every_product_validates(catalog):
    for sku, p in catalog.items():
        ld = jsonld.build(p)
        assert jsonld.validate_product(ld) == [], sku


def test_validator_catches_raw_pim_issues(catalog):
    raw = catalog["UA-1375127"]["seo"]["schema_org"]
    assert "unexpected Offer property '_note'" in jsonld.validate_product(raw)
    assert jsonld.validate_product({"@type": "Thing"})          # missing context/name, wrong type


def test_availability_is_never_published_but_stated_as_simulated(catalog):
    for p in catalog.values():
        ld = jsonld.build(p)
        assert "availability" not in ld.get("offers", {})
        prop = [x for x in ld["additionalProperty"] if x["name"] == "availability"]
        assert prop == [{"@type": "PropertyValue", "name": "availability", "value": C.JSONLD_AVAILABILITY_NOTE}]


def test_prices_match_pim_and_outrun_has_no_offer(catalog):
    for sku, p in catalog.items():
        ld = jsonld.build(p)
        if p["price"] is None:
            assert "offers" not in ld, sku
        else:
            assert ld["offers"]["price"] == p["price"] and ld["offers"]["priceCurrency"] == "USD"


def test_no_rating_without_reviews(catalog):
    assert "aggregateRating" not in jsonld.build(catalog["UA-1375127"])          # Swacket: 0 reviews
    assert jsonld.build(catalog["UA-1366072"])["aggregateRating"]["reviewCount"] == 636


def test_no_private_keys_anywhere(catalog):
    def keys(o):
        if isinstance(o, dict):
            for k, v in o.items():
                yield k
                yield from keys(v)
        elif isinstance(o, list):
            for v in o:
                yield from keys(v)
    for p in catalog.values():
        assert not [k for k in keys(jsonld.build(p)) if k.startswith("_")]


def test_failing_mode_has_no_jsonld(catalog):
    assert jsonld.build(catalog["UA-1375127"], "failing") is None


def test_source_pim_untouched(catalog):
    jsonld.build(catalog["UA-1375127"])
    assert catalog["UA-1375127"]["seo"]["schema_org"]["offers"]["availability"] == "https://schema.org/LimitedAvailability"
