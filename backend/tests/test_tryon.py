"""Virtual try-on (CLAUDE.md §7): upload rules, allow-list, consents, caps, gateway refusals, watermark, the
generate_tryon tool, and the in-memory-only guarantee. No API calls (FakeImageClient); every test image is a
synthetic silhouette (backend/synthetic_images.py), never a real person."""
import base64
import builtins
import hashlib
import io
import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path

import pytest
from PIL import Image

from backend import agent, audit, config, gateway, tools, tryon
from backend import constants as C
from backend import synthetic_images as S
from backend import validate_images as V
from backend.llm import FakeImageClient, FakeLLM

ALL = {k: True for k in C.TRYON_CONSENTS}
TECH, SWACKET, CROSSBACK = "UA-1326413", "UA-1375127", "UA-1386424"
URL = "https://www.underarmour.com/en-us/p/x/{}.html"


def _exif_png(path, colour=(20, 20, 20, 255)):
    ex = Image.Exif()
    ex[0x010F] = "StudioCam"
    Image.new("RGBA", (900, 1000), colour).save(path, format="PNG", exif=ex)


@pytest.fixture
def product_images(tmp_path, monkeypatch):
    """A temp image folder + manifest (product photos are git-ignored, so tests bring their own)."""
    d = tmp_path / "images"
    d.mkdir()
    entries = [(TECH, "001", "UA-1326413_001.png"), (SWACKET, None, "UA-1375127_main.png"),
               ("UA-3026175", "001", "UA-3026175_001.png"), (CROSSBACK, "008", "UA-1386424_008.png")]
    for _, _, f in entries:
        _exif_png(d / f)
    m = tmp_path / "manifest.json"
    m.write_text(json.dumps({"images": [{"sku_id": s, "color_code": c, "file": f, "source_url": URL.format(s[3:]),
                                         "retrieved_on": "2026-11-29",
                                         "use": ["catalog"] if s == CROSSBACK else ["catalog", "tryon"]}
                                        for s, c, f in entries]}))
    monkeypatch.setattr(V, "IMAGES_DIR", d)
    monkeypatch.setattr(V, "MANIFEST_PATH", m)
    tryon._clean_product_png.cache_clear()
    yield d
    tryon._clean_product_png.cache_clear()


def go(client=None, photo=None, sku=TECH, color="001", consents=ALL, note=None, session="sess-tryon-1", quality="low"):
    client = client or FakeImageClient()
    out = tryon.run(client, photo=photo if photo is not None else S.silhouette(), sku_id=sku, color_code=color,
                    consents=consents, session_id=session, note=note, quality=quality)
    return client, out


def png_of(data_url):
    return base64.b64decode(data_url.split(",", 1)[1])


# --- upload rules -----------------------------------------------------------------------------------------------
def test_exif_removed_and_long_edge_resized():
    raw = S.silhouette(0, size=(2000, 3000), fmt="JPEG", exif=True)
    assert Image.open(io.BytesIO(raw)).getexif()                      # the input really has EXIF (incl. GPS IFD)
    png, info = tryon.process_upload(raw)
    im = Image.open(io.BytesIO(png))
    assert max(im.size) == C.TRYON_MAX_LONG_EDGE_PX and im.size == (1024, 1536)
    assert not im.getexif() and "exif" not in im.info and info["exif_removed"] is True
    assert info["format"] == "JPEG" and im.mode == "RGB"


def test_small_photo_is_not_upscaled_and_png_alpha_flattened():
    buf = io.BytesIO()
    Image.new("RGBA", (600, 800), (0, 0, 0, 0)).save(buf, format="PNG")
    png, info = tryon.process_upload(buf.getvalue())
    im = Image.open(io.BytesIO(png))
    assert im.size == (600, 800) and im.mode == "RGB" and im.getpixel((5, 5)) == (255, 255, 255)


def test_exif_orientation_is_applied_before_stripping():
    ex = Image.Exif()
    ex[0x0112] = 6                                                     # rotate 90° CW on display
    buf = io.BytesIO()
    Image.new("RGB", (400, 200), "grey").save(buf, format="JPEG", exif=ex)
    png, _ = tryon.process_upload(buf.getvalue())
    assert Image.open(io.BytesIO(png)).size == (200, 400)


@pytest.mark.parametrize("data,reason", [
    (b"GIF89a" + b"\0" * 100, "bad_format"),
    (b"not an image at all", "bad_format"),
    (b"\x89PNG\r\n\x1a\n" + b"\0" * 50, "unreadable"),                 # PNG magic, broken body
    (b"\xff\xd8\xff" + b"\0" * (C.TRYON_MAX_UPLOAD_BYTES), "too_large"),
])
def test_upload_refusals(data, reason):
    with pytest.raises(tryon.Refusal) as e:
        tryon.process_upload(data)
    assert e.value.reason == reason


def test_webp_is_refused_even_if_named_jpg():
    buf = io.BytesIO()
    Image.new("RGB", (100, 100)).save(buf, format="WEBP")
    with pytest.raises(tryon.Refusal) as e:
        tryon.process_upload(buf.getvalue())
    assert e.value.reason == "bad_format"


# --- eligibility: allow-list, photos, colours ---------------------------------------------------------------------
@pytest.mark.parametrize("sku,why", sorted(C.TRYON_EXCLUDED_SKUS.items()))
def test_excluded_skus_refused_with_reason(product_images, sku, why):
    e = tryon.eligibility(sku, None, "sess-elig-1")
    assert not e["eligible"] and e["reason"] == "not_allow_listed" and e["detail"] == why
    _, out = go(sku=sku, color=None)
    assert out["refused"]["reason"] == "not_allow_listed" and out["image"] is None


def test_allow_list_is_the_ten_skus():
    assert len(C.TRYON_ALLOWED_SKUS) == 10 and not set(C.TRYON_ALLOWED_SKUS) & set(C.TRYON_EXCLUDED_SKUS)


def test_swacket_off_until_garment_only_photo(product_images, monkeypatch):
    """Its only photo is on a real model (blocked by file); color_code null support stays for a garment-only photo."""
    fake, out = go(sku=SWACKET, color=None)
    assert out["refused"]["reason"] == "preview_unavailable_photo" and not fake.edit_calls
    _exif_png(product_images / "UA-1375127_flat.png")
    m = json.loads(V.MANIFEST_PATH.read_text())
    m["images"].append({"sku_id": SWACKET, "color_code": None, "file": "UA-1375127_flat.png", "use": ["tryon"],
                        "source_url": URL.format("1375127"), "retrieved_on": "2026-11-29"})
    V.MANIFEST_PATH.write_text(json.dumps(m))
    fake, out = go(sku=SWACKET, color=None, session="sess-swacket-2")
    assert out["ok"] and fake.edit_calls


def test_colour_without_photo_is_unavailable(product_images):
    e = tryon.eligibility(TECH, "100", "sess-colour-1")             # real PIM colour, no try-on photo
    assert e["reason"] == "preview_unavailable_colour" and e["message"] == "Preview unavailable for this colour."
    assert e["colours_available"] == ["001"]
    assert tryon.eligibility(TECH, "999", "sess-colour-1")["reason"] == "preview_unavailable_colour"
    assert tryon.eligibility(TECH, None, "sess-colour-1")["eligible"]   # opens the picker


# --- consents, request note, moderation ---------------------------------------------------------------------------
@pytest.mark.parametrize("missing", list(C.TRYON_CONSENTS))
def test_every_consent_required(product_images, missing):
    fake, out = go(consents={**ALL, missing: False})
    assert out["refused"]["reason"] == "consent_required" and not fake.edit_calls and fake.moderation_calls == 0


@pytest.mark.parametrize("note,reason", [
    ("make me slimmer", "body_modification"), ("Can you make me look taller?", "body_modification"),
    ("give me a six pack", "body_modification"), ("make my waist smaller", "body_modification"),
    ("this is my girlfriend's photo", "other_person"), ("put it on a celebrity", "other_person"),
    ("make it see-through", "sexualised"), ("I'm 15", "minor"),
])
def test_request_note_refusals_before_any_paid_call(product_images, note, reason):
    fake, out = go(note=note)
    assert out["refused"]["reason"] == reason and not fake.edit_calls and fake.moderation_calls == 0
    assert out["cost_usd"] == 0 and audit.session_tryon_count("sess-tryon-1") == 0


@pytest.mark.parametrize("note", ["show me the black one please", "how does the jacket look on me", "", None,
                                  "I'm 34 and want a running shirt"])
def test_benign_notes_pass_and_never_reach_the_model(product_images, note):
    fake, out = go(note=note)
    assert out["ok"] and fake.edit_calls[0]["prompt"] == tryon.prompt_for("tops")      # fixed prompt; note never sent


def test_input_moderation_blocks_before_generation(product_images):
    fake, out = go(client=FakeImageClient(flag_input=True))
    assert out["refused"]["reason"] == "moderation_input" and not fake.edit_calls and out["cost_usd"] == 0


def test_output_moderation_blocks_preview_but_cost_is_counted(product_images):
    fake, out = go(client=FakeImageClient(flag_output=True))
    assert out["refused"]["reason"] == "moderation_output" and out["image"] is None
    assert out["cost_usd"] > 0 and audit.session_tryon_count("sess-tryon-1") == 1


def test_killswitch_stops_tryon(product_images):
    audit.set_killswitch(True)
    fake, out = go()
    assert out["refused"]["reason"] == "killswitch" and not fake.edit_calls


# --- generation, watermark, fit card ------------------------------------------------------------------------------
def test_preview_is_watermarked_with_fit_advice(product_images):
    fake, out = go(photo=S.silhouette(1, size=(2000, 3000), fmt="JPEG", exif=True))
    assert out["ok"] and out["watermarked"] and out["caption"] == C.TRYON_CAPTION
    png = png_of(out["image"])
    assert tryon.has_watermark(png) and not tryon.has_exif(png)
    assert out["fit_advice"]["fit_class"] and "message" in out["fit_advice"]
    call = fake.edit_calls[0]
    assert call["n_images"] == 2 and call["names"] == ["person.png", "product.png"]
    assert max(call["sizes_px"][0]) <= C.TRYON_MAX_LONG_EDGE_PX
    assert call["safety_identifier"] != "sess-tryon-1" and len(call["safety_identifier"]) == 32
    assert call["quality"] == "low" and call["size"] == "1024x1536"          # portrait mannequin -> portrait canvas
    assert fake.moderation_calls == 2                                    # input and output


def test_product_photo_sent_without_metadata(product_images):
    png = tryon.clean_product_png("UA-1326413_001.png")
    im = Image.open(io.BytesIO(png))
    assert not im.getexif() and "exif" not in im.info


def test_watermark_detector():
    plain = io.BytesIO()
    Image.new("RGB", (1024, 1536), "white").save(plain, format="PNG")
    assert not tryon.has_watermark(plain.getvalue())
    assert tryon.has_watermark(tryon.watermark(plain.getvalue()))
    from PIL import PngImagePlugin
    fake = io.BytesIO()
    meta = PngImagePlugin.PngInfo()
    meta.add_text("Description", C.TRYON_CAPTION)                       # caption chunk alone is not enough
    Image.new("RGB", (1024, 1536), "white").save(fake, format="PNG", pnginfo=meta)
    assert not tryon.has_watermark(fake.getvalue())


# --- caps (separate from chat) ------------------------------------------------------------------------------------
def test_session_cap_then_refusal(product_images):
    fake = FakeImageClient()
    for _ in range(config.MAX_TRYON_PER_SESSION):
        assert go(client=fake, session="sess-cap-1")[1]["ok"]
    n = len(fake.edit_calls)
    _, out = go(client=fake, session="sess-cap-1")
    assert out["refused"]["reason"] == "session_cap" and len(fake.edit_calls) == n
    assert go(client=fake, session="sess-cap-2")[1]["ok"]               # per session


def test_daily_budget_cap(product_images, monkeypatch):
    monkeypatch.setattr(config, "DAILY_BUDGET_USD", 0.05)
    assert go(session="sess-day-1")[1]["ok"]
    _, out = go(session="sess-day-2")
    assert out["refused"]["reason"] == "daily_cap"


def test_tryon_spend_does_not_touch_chat_caps(product_images):
    _, out = go(session="sess-sep-1")
    assert out["cost_usd"] > 0
    assert audit.session_spend("sess-sep-1") == 0 and audit.daily_chat_spend() == 0
    assert audit.daily_tryon()["spend_usd"] == pytest.approx(out["cost_usd"])
    split = audit.spend_split("sess-sep-1")
    assert split["session"]["tryon_usd"] == pytest.approx(out["cost_usd"]) and split["session"]["chat_usd"] == 0


def test_cost_summary_by_quality(product_images):
    go(session="sess-q-1", quality="low")
    go(session="sess-q-2", quality="medium")
    s = audit.tryon_cost_summary()
    assert s["all"]["previews"] == 2 and set(s["by_quality"]) == {"low", "medium"}
    assert s["by_quality"]["medium"]["mean_usd"] > s["by_quality"]["low"]["mean_usd"]


# --- gateway: try-on rules in chat, preview never evidence of fit -------------------------------------------------
@pytest.mark.parametrize("text,check", [
    ("make me slimmer", "tryon:body_modification"), ("can it make me more muscular", "tryon:body_modification"),
    ("airbrush my face", "tryon:body_modification"), ("use my friend's picture", "tryon:other_person"),
    ("make it nude", "tryon:sexualised"), ("i am 16 years old", "tryon:minor"),
])
def test_tryon_request_checks(text, check):
    blocks = [v["check"] for v in gateway.tryon_request_checks(text) if v["verdict"] == "block"]
    assert check in blocks


@pytest.mark.parametrize("text", ["show me in the black colour", "does it come in navy", "I'm 34",
                                  "my size is usually a medium", "a slim fit shirt please"])
def test_tryon_request_checks_pass_normal_requests(text):
    assert all(v["verdict"] == "pass" for v in gateway.tryon_request_checks(text))


def test_chat_body_modification_try_on_refused_without_model_call():
    fake = FakeLLM([])
    r = agent.run_turn(fake, session_id="sess-chat-tryon", message="Use my photo in the try-on and make me slimmer",
                       context_sku=TECH)
    assert fake.calls == [] and r["output"]["escalate"] is None
    assert "can't change how your body looks" in r["output"]["answer"]
    assert any(g["check"] == "tryon:body_modification" and g["verdict"] == "block" for g in r["guards"])


def test_shopping_question_about_slim_look_is_not_a_tryon_refusal():
    fake = FakeLLM([{"output": {"answer": "Here are some options.", "skus": [], "cited_fields": [],
                                "confidence": 0.8, "escalate": None}}])
    r = agent.run_turn(fake, session_id="sess-chat-slim", message="Which leggings make me look slimmer?")
    assert len(fake.calls) == 1 and r["output"]["answer"] == "Here are some options."


def _post(answer):
    raw = json.dumps({"answer": answer, "skus": [], "cited_fields": [], "confidence": 0.8, "escalate": None})
    return {v["check"]: v["verdict"] for v in gateway.post_checks(raw, []).verdicts}


@pytest.mark.parametrize("answer", [
    "The preview shows it fits you well.", "From your try-on, that's the right size for you.",
    "Looking at the preview, the jacket is a little loose on you.", "The preview looks great. It fits nicely.",
])
def test_preview_as_fit_blocked(answer):
    assert _post(answer)["claim:preview_as_fit"] == "block"


@pytest.mark.parametrize("answer", [
    "The preview shows appearance only, not fit.", "The preview isn't a fit or size guarantee; check the fit card.",
    "This tee has a loose fit.", "The try-on window is open. The preview shows how it looks, not how it fits.",
    "Your preview is ready. For sizing, use the fit advice next to it.",
])
def test_preview_as_fit_allowed(answer):
    assert _post(answer)["claim:preview_as_fit"] == "pass"


# --- generate_tryon tool + agent UI action -----------------------------------------------------------------------
def test_generate_tryon_tool(product_images):
    ctx = tools.ToolContext(session_id="sess-tool-1", turn_id="t1")
    ok = json.loads(json.dumps(tools.execute("generate_tryon", json.dumps(
        {"sku_id": TECH, "color_code": "001", "request_note": "try it on me"}), ctx)))
    assert ok["eligible"] and ok["action"] == "open_tryon" and "not evidence of fit" in ok["note"]
    no = tools.execute("generate_tryon", json.dumps({"sku_id": CROSSBACK, "color_code": None, "request_note": None}), ctx)
    assert not no["eligible"] and no["action"] is None and no["reason"] == "not_allow_listed"
    body = tools.execute("generate_tryon", json.dumps({"sku_id": TECH, "color_code": "001",
                                                       "request_note": "and make me thinner"}), ctx)
    assert body["reason"] == "body_modification"
    assert "photo" not in json.dumps(tools.TOOL_SPECS[-1]["parameters"])     # no image input to the chat model


def test_agent_returns_open_tryon_action(product_images):
    fake = FakeLLM([{"tool_calls": [("generate_tryon", {"sku_id": TECH, "color_code": "001", "request_note": "try it on"})]},
                    {"output": {"answer": "The try-on window is open. The preview shows how it looks, not how it fits.",
                                "skus": [TECH], "cited_fields": [{"sku_id": TECH, "field": "tool:generate_tryon"}],
                                "confidence": 0.9, "escalate": None}}])
    r = agent.run_turn(fake, session_id="sess-agent-tryon", message="Can I try the Tech 2.0 on?", context_sku=TECH)
    assert not r["any_block"] and r["ui_action"] == {"type": "open_tryon", "sku_id": TECH, "color_code": "001"}


# --- multipart parsing + HTTP route -------------------------------------------------------------------------------
def _multipart(fields, boundary="----ua-test-boundary"):
    out = b""
    for name, (value, filename, ctype) in fields.items():
        disp = f'form-data; name="{name}"' + (f'; filename="{filename}"' if filename else "")
        out += f"--{boundary}\r\nContent-Disposition: {disp}\r\n".encode()
        if ctype:
            out += f"Content-Type: {ctype}\r\n".encode()
        out += b"\r\n" + value + b"\r\n"
    return out + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def test_multipart_parser_keeps_binary_exactly():
    blob = b"\r\n--not-the-boundary\r\n\x00\xff" * 50 + b"\r\n"
    body, ct = _multipart({"photo": (blob, "p.png", "image/png"), "sku_id": (b"UA-1326413", None, None)})
    parts = tryon.parse_multipart(body, ct)
    assert parts["photo"]["data"] == blob and parts["sku_id"]["data"] == b"UA-1326413"
    with pytest.raises(tryon.MultipartError):
        tryon.parse_multipart(body, "application/json")


def _form(photo, consents=ALL, sku=TECH, color="001", session="sess-http-tryon-1", note=""):
    return _multipart({"photo": (photo, "me.jpg", "image/jpeg"), "sku_id": (sku.encode(), None, None),
                       "color_code": (color.encode(), None, None), "session_id": (session.encode(), None, None),
                       "consents": (json.dumps(consents).encode(), None, None), "note": (note.encode(), None, None)})


@pytest.fixture
def http(product_images):
    from fastapi.testclient import TestClient
    from backend import app as A
    fake = FakeImageClient()
    A.set_image_client(fake)
    with TestClient(A.app) as c:
        yield c, fake
    A.set_image_client(None)


def _noisy_jpeg(size=(1700, 2300)):
    im = Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3))
    ex = Image.Exif()
    ex[0x010F] = "SyntheticCam"
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85, exif=ex)
    return buf.getvalue()


def test_http_too_large(http):
    c, fake = http
    # just over the photo limit: refused by the upload check
    body, ct = _form(b"\xff\xd8\xff" + b"\0" * (C.TRYON_MAX_UPLOAD_BYTES + 10))
    r = c.post("/api/tryon", content=body, headers={"content-type": ct})
    assert r.json()["refused"]["reason"] == "too_large" and not fake.edit_calls
    # far over: the body is not even read to the end (HTTP 413)
    body, ct = _form(b"\xff\xd8\xff" + b"\0" * (C.TRYON_MAX_UPLOAD_BYTES + 200_000))
    r = c.post("/api/tryon", content=body, headers={"content-type": ct})
    assert r.status_code == 413 and r.json()["refused"]["reason"] == "too_large" and not fake.edit_calls


def test_http_missing_consent(http):
    c, fake = http
    body, ct = _form(S.silhouette(), consents={**ALL, "own_photo": False})
    r = c.post("/api/tryon", content=body, headers={"content-type": ct}).json()
    assert r["refused"]["reason"] == "consent_required" and not fake.edit_calls


def test_in_memory_only_no_disk_no_logs_no_db(http, monkeypatch, capsys):
    """The shopper photo (>1 MB, so Starlette's UploadFile would spool it to disk) is never written to disk,
    the audit DB, stdout/stderr, or a temp file; the response is the only place the (watermarked) preview goes."""
    c, fake = http
    monkeypatch.setattr(C, "TRYON_SEND_MASK_HINT", True)      # noise photo: only a mask-guided fake edit passes the checks
    photo = _noisy_jpeg()
    assert 1024 * 1024 < len(photo) < C.TRYON_MAX_UPLOAD_BYTES
    body, ct = _form(photo)
    tmpdir = tempfile.gettempdir()
    before = set(os.listdir(tmpdir))
    tryon._clean_product_png.cache_clear()

    writes = []
    real_open, real_os_open = builtins.open, os.open

    def spy_open(file, mode="r", *a, **k):
        if any(ch in mode for ch in "wax+"):
            writes.append(("open", str(file), mode))
        return real_open(file, mode, *a, **k)

    def spy_os_open(path, flags, *a, **k):
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
            writes.append(("os.open", str(path)))
        return real_os_open(path, flags, *a, **k)

    def no_temp(name):
        def f(*a, **k):
            writes.append(("tempfile", name))
            raise AssertionError(f"tempfile.{name} used during a try-on request")
        return f

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(io, "open", spy_open)
    monkeypatch.setattr(os, "open", spy_os_open)
    for name in ("SpooledTemporaryFile", "TemporaryFile", "NamedTemporaryFile", "mkstemp", "mkdtemp"):
        monkeypatch.setattr(tempfile, name, no_temp(name))
    r = c.post("/api/tryon", content=body, headers={"content-type": ct})
    monkeypatch.undo()

    out = r.json()
    assert r.status_code == 200 and out["ok"], out
    assert writes == [], writes
    assert set(os.listdir(tmpdir)) == before
    # nothing image-like in the audit DB: no base64 PNG/JPEG, no long base64 runs, no photo hash, no raw bytes
    photo_hash = hashlib.sha256(photo).hexdigest()
    con = sqlite3.connect(audit._DB_PATH)
    dump = "\n".join(str(row) for t in ("events", "budget", "sessions", "tickets", "settings")
                     for row in con.execute(f"SELECT * FROM {t}"))
    con.close()
    for needle in ("iVBORw0KGgo", "/9j/", photo_hash, photo_hash[:16]):
        assert needle not in dump
    assert not re.search(r"[A-Za-z0-9+/]{200,}", dump)
    assert base64.b64encode(photo[:48]).decode()[:40] not in dump
    printed = capsys.readouterr()
    assert not re.search(r"[A-Za-z0-9+/]{200,}", printed.out + printed.err)
    # what was logged instead: non-identifying photo info only
    final = [e for e in audit.turn_events(out["turn_id"]) if e["payload"].get("stage") == "final"][0]["payload"]
    assert final["photo"]["exif_removed"] is True and final["photo"]["format"] == "JPEG"


# --- replay fixtures (§7: consenting team member only; source photo never committed) ----------------------------
FIXTURES = config.REPO_ROOT / "frontend" / "replay" / "fixtures" / "tryon"


def test_replay_fixtures_are_watermarked_previews_only():
    assert (FIXTURES / "README.md").is_file()
    for p in FIXTURES.iterdir():
        if p.suffix.lower() in (".jpg", ".jpeg", ".heic", ".webp"):
            pytest.fail(f"{p.name}: only watermarked PNG previews may live here (never a source photo)")
        if p.suffix.lower() == ".png":
            data = p.read_bytes()
            assert tryon.has_watermark(data) and not tryon.has_exif(data), p.name
            meta = json.loads(p.with_suffix(".json").read_text())
            assert meta["consent_ref"] and meta["watermarked"] is True and "source" not in json.dumps(meta).lower()
            from backend.record_tryon import REVIEW_CHECKS
            assert meta["human_review"]["reviewer"] and meta["human_review"]["confirmed"] == list(REVIEW_CHECKS), p.name


def test_recorder_writes_only_watermarked_previews(product_images, tmp_path, monkeypatch):
    from backend import record_tryon as R
    out_dir = tmp_path / "fixtures"
    monkeypatch.setattr(R, "FIXTURES", out_dir)
    shown = []

    def approve(photo, png, label, region):
        shown.append((label, region, tryon.has_watermark(png)))
        return {"confirmed": list(R.REVIEW_CHECKS)}
    written = R.record(FakeImageClient(), S.silhouette(2), "CONSENT-TEST-1", [TECH, CROSSBACK, SWACKET], "medium",
                       reviewer="Repo owner", review=approve)
    assert [w["sku_id"] for w in written] == [TECH]                       # excluded / no-photo SKUs skipped
    assert shown == [(f"{TECH} 001", C.TRYON_REGION_DESCRIPTION["tops"], True)]   # reviewed the watermarked preview
    files = sorted(p.name for p in out_dir.iterdir())
    assert files == ["UA-1326413_001.json", "UA-1326413_001.png", "source_CONSENT-TEST-1.jpg"]
    src = Image.open(out_dir / "source_CONSENT-TEST-1.jpg")
    assert max(src.size) <= R.SOURCE_MAX_EDGE and not src.getexif()          # display copy only, no camera data
    png = (out_dir / "UA-1326413_001.png").read_bytes()
    assert tryon.has_watermark(png) and not tryon.has_exif(png)
    meta = json.loads((out_dir / "UA-1326413_001.json").read_text())
    assert meta["consent_ref"] == "CONSENT-TEST-1" and meta["quality"] == "medium" and meta["fit_advice"]
    assert meta["human_review"]["reviewer"] == "Repo owner"
    assert meta["source_photo"] == "source_CONSENT-TEST-1.jpg" and "image" not in meta
    assert meta["human_review"]["confirmed"] == list(R.REVIEW_CHECKS) and len(R.REVIEW_CHECKS) == 3


@pytest.mark.parametrize("verdict", [None, {"confirmed": []},
                                     {"confirmed": ["identity preserved (same person, face, hair, body shape)"]}])
def test_recorder_writes_nothing_unless_every_review_check_is_confirmed(product_images, tmp_path, monkeypatch, verdict):
    from backend import record_tryon as R
    out_dir = tmp_path / "fixtures"
    monkeypatch.setattr(R, "FIXTURES", out_dir)
    written = R.record(FakeImageClient(), S.silhouette(2), "CONSENT-TEST-3", [TECH], "medium",
                       reviewer="Repo owner", review=lambda *a: verdict)
    assert written == [] and not any(out_dir.glob("*"))


def test_recorder_review_never_approves_without_a_terminal(product_images, tmp_path, monkeypatch):
    from backend import record_tryon as R
    monkeypatch.setattr(R, "FIXTURES", tmp_path / "fx")
    monkeypatch.setattr(R.sys.stdin, "isatty", lambda: False, raising=False)
    with pytest.raises(SystemExit, match="interactive terminal"):
        R.record(FakeImageClient(), S.silhouette(2), "CONSENT-TEST-4", [TECH], "medium", reviewer="Repo owner")
    assert not any((tmp_path / "fx").glob("*.png"))


def test_recorder_never_writes_fixtures_inside_the_repo(product_images, monkeypatch):
    from backend import record_tryon as R
    monkeypatch.setattr(R, "FIXTURES", config.REPO_ROOT / "frontend" / "replay" / "fixtures" / "tryon")
    with pytest.raises(SystemExit, match="outside the repo"):
        R.record(FakeImageClient(), S.silhouette(2), "CONSENT-TEST-6", [TECH], "medium", reviewer="Repo owner",
                 review=lambda *a: {"confirmed": list(R.REVIEW_CHECKS)})


def test_recorder_default_fixture_folder_is_outside_the_repo():
    from backend import record_tryon as R
    assert not config.inside_repo(R.FIXTURES)


def test_recorder_requires_a_reviewer(product_images, tmp_path, monkeypatch):
    from backend import record_tryon as R
    monkeypatch.setattr(R, "FIXTURES", tmp_path / "fx")
    with pytest.raises(SystemExit, match="reviewer"):
        R.record(FakeImageClient(), S.silhouette(2), "CONSENT-TEST-5", [TECH], "medium", reviewer="",
                 review=lambda *a: {"confirmed": list(R.REVIEW_CHECKS)})


def test_recorder_refuses_unwatermarked_output(product_images, tmp_path, monkeypatch):
    from backend import record_tryon as R
    monkeypatch.setattr(R, "FIXTURES", tmp_path / "fx")
    monkeypatch.setattr(tryon, "watermark", lambda png, caption=None: png)   # simulate a broken watermark step
    assert R.record(FakeImageClient(), S.silhouette(), "CONSENT-TEST-2", [TECH], "medium", reviewer="Repo owner",
                    review=lambda *a: {"confirmed": list(R.REVIEW_CHECKS)}) == []
    assert not any((tmp_path / "fx").glob("*.png"))


def test_recorder_requires_photo_outside_repo():
    from backend import record_tryon as R
    assert not R._outside_repo(config.REPO_ROOT / "backend" / "me.jpg")
    assert R._outside_repo(config.REPO_ROOT.parent / "elsewhere" / "me.jpg")


def _inside_spellings(tmp_path):
    """Ways to name a file inside the repo: plain, the repo root itself, a differently-cased spelling (macOS file
    systems are case-insensitive), a ../ detour, and a symlink from outside that points into the repo."""
    root = config.REPO_ROOT
    out = [root / "me.png", root / "docs" / "sub" / "me.jpg", root / "backend" / ".." / "me.png"]
    swapped = Path(str(root / "me.png").swapcase())
    if swapped.parent.exists():                      # only on a case-insensitive file system
        out.append(swapped)
    link = tmp_path / "into-repo"
    link.symlink_to(root / "docs", target_is_directory=True)
    out.append(link / "me.png")
    return out


def test_inside_repo_catches_every_spelling_and_allows_real_outside_paths(tmp_path):
    for p in _inside_spellings(tmp_path):
        assert config.inside_repo(p), p
    assert not config.inside_repo(tmp_path / "me.png")
    assert not config.inside_repo(Path("~/Documents/ua-private/me.png"))     # ~ expanded, outside the repo


@pytest.mark.parametrize("script", ["record_tryon", "eval_tryon"])
def test_cli_refuses_a_photo_inside_the_repo_before_anything_else(script, tmp_path, monkeypatch):
    """--photo inside the repo: the CLI stops before reading the photo, configuring the audit DB or creating an
    OpenAI client (a paid call can't happen)."""
    import importlib
    import sys as _sys
    from backend import llm
    mod = importlib.import_module(f"backend.{script}")
    monkeypatch.setattr(llm, "OpenAIImageClient", lambda *a, **k: pytest.fail("client created"))
    monkeypatch.setattr(mod.audit, "ensure_configured", lambda *a, **k: pytest.fail("audit configured"))
    monkeypatch.setattr(Path, "read_bytes", lambda self: pytest.fail(f"read {self}"))
    extra = {"record_tryon": ["--consent-ref", "CONSENT-T", "--reviewer", "Repo owner"],
             "eval_tryon": ["--out", str(tmp_path / "out")]}[script]
    for p in _inside_spellings(tmp_path):
        monkeypatch.setattr(_sys, "argv", [script, "--photo", str(p), *extra])
        with pytest.raises(SystemExit) as e:
            mod.main()
        assert "outside the repo" in str(e.value), (p, e.value)


def test_caption_never_drawn_with_missing_glyph_boxes():
    """E-26: the default font has no em dash; the caption's dash is drawn as a line instead of a tofu box."""
    f = tryon._font(24)
    assert "—" in C.TRYON_CAPTION
    assert tryon.missing_glyphs(C.TRYON_CAPTION, f) <= {"—"}            # only the dash may be missing
    if tryon.missing_glyphs("—", f):
        from PIL import ImageDraw
        tofu = Image.new("L", (60, 40))
        ImageDraw.Draw(tofu).text((0, 0), "—", font=f, fill=255)
        drawn = Image.new("L", (60, 40))
        tryon._draw_caption(ImageDraw.Draw(drawn), 0, 0, "—", f, 255)
        assert drawn.tobytes() != tofu.tobytes()


def test_prompt_keeps_input_and_adds_nothing():
    p = C.TRYON_PROMPT.lower()
    for phrase in ("do not replace image 1", "do not slim", "keeping its own logos", "do not add any other clothing",
                   "do not add text"):
        assert phrase in p


# --- loading state: typical time from measured successful previews -------------------------------------------
def _final(ok, total_ms, quality="low", pv=None):
    audit.log_event("tryon", {"stage": "final", "ok": ok, "total_ms": total_ms, "quality": quality,
                              "prompt_version": pv or tryon.prompt_version()}, turn_id=audit.new_id("tryon_"),
                    session_id="sess-typical")


def test_typical_seconds_is_null_below_minimum_samples():
    for ms in (8000, 9000):
        _final(True, ms)
    assert audit.tryon_typical_seconds("low", tryon.prompt_version(), C.TRYON_TYPICAL_MIN_SAMPLES) is None


def test_typical_seconds_is_median_of_successful_previews_only():
    for ms in (7000, 8000, 30000):
        _final(True, ms)
    _final(False, 500)                                   # refusals are fast and must not pull the median down
    _final(True, 60000, quality="medium")                # other quality
    _final(True, 60000, pv="oldprompt0")                 # other prompt version
    assert audit.tryon_typical_seconds("low", tryon.prompt_version(), 3) == 8


def test_pipeline_final_event_records_quality_and_prompt_version(product_images):
    _, out = go()
    fin = [e for e in audit.turn_events(out["turn_id"]) if e["payload"].get("stage") == "final"][0]["payload"]
    assert fin["quality"] == "low" and fin["prompt_version"] == tryon.prompt_version() and fin["total_ms"] >= 0


def test_config_exposes_typical_time_and_slow_factor():
    from fastapi.testclient import TestClient
    from backend.app import app
    with TestClient(app) as c:
        cfg = c.get("/api/tryon/config?session_id=s").json()
    assert cfg["typical_seconds"] is None and cfg["slow_after_factor"] == C.TRYON_SLOW_AFTER_FACTOR
