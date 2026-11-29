"""Live try-on test (one low-quality preview, ~$0.03). Synthetic silhouette only. Run: pytest -m live"""
import base64
import os

import pytest

from backend import config, tryon
from backend import constants as C
from backend import synthetic_images as S
from backend import validate_images as V

pytestmark = [pytest.mark.live,
              pytest.mark.skipif(not os.getenv("OPENAI_API_KEY"), reason="no OPENAI_API_KEY"),
              pytest.mark.skipif(not (V.IMAGES_DIR / "UA-1326413_001.png").is_file(), reason="product photos are local")]


def test_live_preview_is_generated_moderated_and_watermarked():
    from backend.llm import OpenAIImageClient
    client = OpenAIImageClient()
    assert client.model == config.OPENAI_IMAGE_MODEL == C.DEFAULT_IMAGE_MODEL
    res = tryon.run(client, photo=S.silhouette(0), sku_id="UA-1326413", color_code="001",
                    consents={k: True for k in C.TRYON_CONSENTS}, session_id="live-tryon-test-1", quality="low")
    assert res["ok"], res["refused"]
    png = base64.b64decode(res["image"].split(",", 1)[1])
    assert tryon.has_watermark(png) and not tryon.has_exif(png)
    assert 0 < res["cost_usd"] < 0.10 and res["usage"]["input_image_tokens"] > 0
    assert sum(1 for g in res["guards"] if g["check"] == "moderation" and g["verdict"] == "pass") == 2
    assert res["fit_advice"]["fit_class"]
    # region control (P1): mannequin's exact body points (the session-wide test locator), live model output
    att = res["checks"]["per_attempt"][-1]
    assert res["region"]["kind"] == "tops" and att["outside_identical"]
    assert att["alignment"] >= C.TRYON_ALIGNMENT_MIN and att["region_changed"] >= C.TRYON_REGION_CHANGED_MIN
