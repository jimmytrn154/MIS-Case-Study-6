"""§4.7: docs/business_rules.md must match what gen_docs renders from constants.py."""
from backend import constants as C
from backend import gen_docs


def test_business_rules_doc_is_up_to_date():
    assert gen_docs.OUT_PATH.exists(), "run: python -m backend.gen_docs"
    assert gen_docs.OUT_PATH.read_text(encoding="utf-8") == gen_docs.render(), \
        "docs/business_rules.md is stale; run: python -m backend.gen_docs"


def test_doc_states_key_numbers_and_shopper_choice():
    doc = gen_docs.render()
    assert "35%" in doc and "**8%**" in doc
    assert "The shopper chooses among the offered options" in doc
    for s in C.HIGH_RISK_SKUS + C.SALE_TAG_PENDING_CONFIRMATION_SKUS:
        assert s in doc


def test_doc_states_pickup_and_no_price_code_on_c():
    doc = gen_docs.render()
    assert "No price-reducing code on C-tier" in doc
    assert "including an all-C-tier cart" in doc


def test_doc_states_pickup_once_per_order():
    assert "PICKUP is awarded **once per order** when at least one line is picked up in store" in gen_docs.render()
