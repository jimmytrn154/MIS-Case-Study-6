"""§4.5 fit_advice."""
import pytest

from backend import constants as C
from backend import rules

HIGH = {"UA-1366072", "UA-6003983", "UA-1386424", "UA-3026179"}


def test_handoff_set_is_exactly_the_four_high_risk(catalog):
    handoff = {s for s in catalog if rules.fit_advice(s, catalog)["handoff"]}
    assert handoff == HIGH


def test_output_shape(catalog):
    keys = {"fit_class", "fit_conflict", "size_advice", "size_risk_score", "fit_confidence",
            "return_risk_tier", "drivers", "handoff", "message"}
    for s in catalog:
        assert keys <= set(rules.fit_advice(s, catalog))


def test_handoff_queue(catalog):
    for s in catalog:
        fa = rules.fit_advice(s, catalog)
        assert fa["handoff_queue"] == ("fit_specialist" if s in HIGH else None)


@pytest.mark.parametrize("advice", list(C.FIT_MESSAGES))
def test_message_template_per_size_advice(catalog, advice):
    skus = [s for s, p in catalog.items() if p["fit_sizing"]["size_advice"] == advice]
    assert skus, f"no SKU uses {advice}"
    for s in skus:
        assert rules.fit_advice(s, catalog)["message"].startswith(C.FIT_MESSAGES[advice])


def test_fit_conflict_said_plainly(catalog):
    for s, p in catalog.items():
        msg = rules.fit_advice(s, catalog)["message"]
        assert (C.FIT_CONFLICT_MESSAGE in msg) == p["fit_sizing"]["fit_conflict"]
    assert C.FIT_CONFLICT_MESSAGE in rules.fit_advice("UA-1326413", catalog)["message"]   # Tech 2.0


def test_no_size_grid(catalog):
    for s in catalog:
        fa = rules.fit_advice(s, catalog)
        assert fa["size_list_note"] == "Size list not published on the product page."
        assert not any(k in fa for k in ("sizes", "size_grid", "size_list"))


def test_scenario2_charged_assert_w_half_size_up_wide_d(catalog):
    fa = rules.fit_advice("UA-3026179", catalog)
    assert fa["size_advice"] == "consider_half_size_up" and fa["handoff"] is True
    assert "wide_D" in fa["width_options"]


def test_scenario1_coldgear_mock_handoff(catalog):
    fa = rules.fit_advice("UA-1366072", catalog)
    assert fa["handoff"] is True and fa["size_advice"] == "consider_size_up"
