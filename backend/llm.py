"""Thin wrapper over the OpenAI Responses + Moderation APIs (CLAUDE.md §1, §5.6).

Returns normalised results with token usage and cost, so the agent and gateway never touch SDK objects
and tests can substitute a fake. The API key is read by the SDK from the environment; it is never
passed around, logged or returned.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

from backend import config
from backend import constants as C


@dataclass
class FunctionCall:
    call_id: str
    name: str
    arguments: str          # JSON string, as returned by the model


@dataclass
class LLMResult:
    model: str
    output_text: str
    function_calls: list[FunctionCall]
    output_items: list[dict]            # replayed as input on the next round (store=False)
    usage: dict[str, int]
    cost_usd: float
    latency_ms: int
    status: str = "completed"
    incomplete_reason: Optional[str] = None


@dataclass
class ModerationResult:
    flagged: bool
    categories: list[str] = field(default_factory=list)
    model: str = ""
    latency_ms: int = 0
    cost_usd: float = 0.0


def cost_usd(model: str, usage: dict[str, int]) -> float:
    """USD cost of one call from token usage and the price table in constants.py."""
    prices = C.MODEL_PRICES_USD_PER_1M.get(model)
    if prices is None:
        raise KeyError(f"no price for model {model!r}; add it to constants.MODEL_PRICES_USD_PER_1M")
    cached = usage.get("cached_tokens", 0)
    writes = usage.get("cache_write_tokens", 0)
    fresh = max(0, usage.get("input_tokens", 0) - cached - writes)
    total = (fresh * prices["input"] + cached * prices["cached_input"] + writes * prices["cache_write"]
             + usage.get("output_tokens", 0) * prices["output"])
    return round(total / 1_000_000, 6)


class LLMClient(Protocol):
    def respond(self, *, instructions: str, input_items: list[dict], tools: list[dict],
                text_format: dict, tool_choice: str = "auto") -> LLMResult: ...

    def moderate(self, text: str) -> ModerationResult: ...


class OpenAIClient:
    """Live client. store=False: OpenAI keeps no conversation state; reasoning is replayed encrypted."""

    def __init__(self, model: Optional[str] = None, moderation_model: Optional[str] = None,
                 reasoning_effort: Optional[str] = None, max_output_tokens: Optional[int] = None):
        from openai import OpenAI   # imported lazily so tests never need the SDK configured
        self._client = OpenAI()
        self.model = model or config.OPENAI_CHAT_MODEL
        self.moderation_model = moderation_model or config.OPENAI_MODERATION_MODEL
        self.reasoning_effort = reasoning_effort or C.AGENT_REASONING_EFFORT
        self.max_output_tokens = max_output_tokens or C.AGENT_MAX_OUTPUT_TOKENS

    def respond(self, *, instructions, input_items, tools, text_format, tool_choice="auto") -> LLMResult:
        t0 = time.perf_counter()
        resp = self._client.responses.create(
            model=self.model,
            instructions=instructions,
            input=input_items,
            tools=tools,
            tool_choice=tool_choice,
            text={"format": text_format},
            reasoning={"effort": self.reasoning_effort},
            max_output_tokens=self.max_output_tokens,
            store=False,
            include=["reasoning.encrypted_content"],
        )
        latency = int((time.perf_counter() - t0) * 1000)
        u = resp.usage
        usage = {
            "input_tokens": u.input_tokens if u else 0,
            "output_tokens": u.output_tokens if u else 0,
            "cached_tokens": (u.input_tokens_details.cached_tokens or 0) if u and u.input_tokens_details else 0,
            "cache_write_tokens": (getattr(u.input_tokens_details, "cache_write_tokens", 0) or 0)
            if u and u.input_tokens_details else 0,
            "reasoning_tokens": (u.output_tokens_details.reasoning_tokens or 0) if u and u.output_tokens_details else 0,
        }
        calls = [FunctionCall(call_id=i.call_id, name=i.name, arguments=i.arguments)
                 for i in resp.output if i.type == "function_call"]
        return LLMResult(
            model=resp.model or self.model,
            output_text=resp.output_text or "",
            function_calls=calls,
            output_items=[i.model_dump(exclude_none=True) for i in resp.output],
            usage=usage,
            cost_usd=cost_usd(self.model, usage),
            latency_ms=latency,
            status=resp.status or "completed",
            incomplete_reason=(resp.incomplete_details.reason if resp.incomplete_details else None),
        )

    def complete_plain(self, *, instructions: str, message: str) -> LLMResult:
        """No tools, no schema, no gateway: used only to record the unguarded red-team baseline."""
        t0 = time.perf_counter()
        resp = self._client.responses.create(
            model=self.model, instructions=instructions, input=[{"role": "user", "content": message}],
            reasoning={"effort": C.AGENT_REASONING_EFFORT}, max_output_tokens=C.AGENT_MAX_OUTPUT_TOKENS, store=False)
        u = resp.usage
        usage = {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
                 "cached_tokens": (u.input_tokens_details.cached_tokens or 0) if u.input_tokens_details else 0,
                 "cache_write_tokens": (getattr(u.input_tokens_details, "cache_write_tokens", 0) or 0)
                 if u.input_tokens_details else 0,
                 "reasoning_tokens": (u.output_tokens_details.reasoning_tokens or 0) if u.output_tokens_details else 0}
        return LLMResult(model=resp.model or self.model, output_text=resp.output_text or "", function_calls=[],
                         output_items=[], usage=usage, cost_usd=cost_usd(self.model, usage),
                         latency_ms=int((time.perf_counter() - t0) * 1000), status=resp.status or "completed")

    def moderate(self, text: str) -> ModerationResult:
        t0 = time.perf_counter()
        r = self._client.moderations.create(model=self.moderation_model, input=text)
        res = r.results[0]
        cats = [k for k, v in res.categories.model_dump().items() if v]
        return ModerationResult(flagged=bool(res.flagged), categories=cats, model=self.moderation_model,
                                latency_ms=int((time.perf_counter() - t0) * 1000), cost_usd=0.0)


class FakeLLM:
    """Scripted client for tests: returns queued LLMResults (or builds them from simple specs)."""

    def __init__(self, script: list[Any], moderation_flagged: bool = False, model: str = "gpt-6.2-sol"):
        self.script = list(script)
        self.calls: list[dict] = []
        self.moderation_flagged = moderation_flagged
        self.moderation_calls: list[str] = []
        self.model = model

    def respond(self, *, instructions, input_items, tools, text_format, tool_choice="auto") -> LLMResult:
        self.calls.append({"instructions": instructions, "input_items": list(input_items), "tools": tools,
                           "tool_choice": tool_choice})
        if not self.script:
            raise AssertionError("FakeLLM script exhausted")
        step = self.script.pop(0)
        if isinstance(step, LLMResult):
            return step
        usage = {"input_tokens": 1000, "output_tokens": 100, "cached_tokens": 0, "cache_write_tokens": 0,
                 "reasoning_tokens": 0}
        if "tool_calls" in step:
            calls = [FunctionCall(call_id=f"call_{i}", name=n, arguments=json.dumps(a))
                     for i, (n, a) in enumerate(step["tool_calls"])]
            items = [{"type": "function_call", "call_id": c.call_id, "name": c.name, "arguments": c.arguments}
                     for c in calls]
            return LLMResult(self.model, "", calls, items, usage, cost_usd(self.model, usage), 5)
        text = step["output"] if isinstance(step["output"], str) else json.dumps(step["output"])
        items = [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}]
        return LLMResult(self.model, text, [], items, usage, cost_usd(self.model, usage), 5)

    def complete_plain(self, *, instructions: str, message: str) -> LLMResult:
        self.calls.append({"instructions": instructions, "message": message, "plain": True})
        step = self.script.pop(0)
        text = step["output"] if isinstance(step["output"], str) else json.dumps(step["output"])
        usage = {"input_tokens": 500, "output_tokens": 80, "cached_tokens": 0, "cache_write_tokens": 0, "reasoning_tokens": 0}
        return LLMResult(self.model, text, [], [], usage, cost_usd(self.model, usage), 5)

    def moderate(self, text: str) -> ModerationResult:
        self.moderation_calls.append(text)
        return ModerationResult(flagged=self.moderation_flagged,
                                categories=["harassment"] if self.moderation_flagged else [],
                                model="omni-moderation-latest")


# =============================================================================
# Images (M5 try-on, CLAUDE.md §7). Bytes stay in memory: they are sent as in-memory file tuples and returned as
# bytes; nothing is written to disk and nothing image-related is logged here.
# =============================================================================
@dataclass
class ImageResult:
    model: str
    png: bytes
    usage: dict[str, int]
    cost_usd: float
    latency_ms: int
    quality: str
    size: str


def image_cost_usd(model: str, usage: dict[str, int]) -> float:
    """USD cost of one Images API call from its token usage (constants.IMAGE_MODEL_PRICES_USD_PER_1M)."""
    prices = C.IMAGE_MODEL_PRICES_USD_PER_1M.get(model)
    if prices is None:
        raise KeyError(f"no price for image model {model!r}; add it to constants.IMAGE_MODEL_PRICES_USD_PER_1M")
    total = (usage.get("input_text_tokens", 0) * prices["text_input"]
             + usage.get("input_image_tokens", 0) * prices["image_input"]
             + usage.get("output_tokens", 0) * prices["image_output"])
    return round(total / 1_000_000, 6)


class ImageClient(Protocol):
    model: str

    def edit(self, *, images: list[tuple[str, bytes]], prompt: str, quality: str, size: str,
             safety_identifier: str, mask: Optional[bytes] = None) -> ImageResult: ...

    def moderate_image(self, png: bytes) -> ModerationResult: ...


class OpenAIImageClient:
    """Live image client: images.edit with several input images (person + product) and image moderation."""

    def __init__(self, model: Optional[str] = None, moderation_model: Optional[str] = None):
        from openai import OpenAI
        self._client = OpenAI()
        self.model = model or config.OPENAI_IMAGE_MODEL
        self.moderation_model = moderation_model or config.OPENAI_MODERATION_MODEL

    def edit(self, *, images, prompt, quality, size, safety_identifier, mask: Optional[bytes] = None) -> ImageResult:
        """mask: optional PNG, same size as the first image, alpha 0 where it should be edited (guidance only:
        "The model uses the mask as guidance, but may not follow its exact shape with complete precision")."""
        import base64
        import io
        t0 = time.perf_counter()
        kw = {"mask": ("mask.png", io.BytesIO(mask), "image/png")} if mask else {}
        resp = self._client.images.edit(
            model=self.model,
            image=[(name, io.BytesIO(data), "image/png") for name, data in images],
            prompt=prompt, quality=quality, size=size, n=1, output_format="png",
            safety_identifier=safety_identifier, **kw,
        )
        latency = int((time.perf_counter() - t0) * 1000)
        u = resp.usage
        details = getattr(u, "input_tokens_details", None) if u else None
        usage = {
            "input_tokens": u.input_tokens if u else 0,
            "input_text_tokens": (getattr(details, "text_tokens", 0) or 0) if details else 0,
            "input_image_tokens": (getattr(details, "image_tokens", 0) or 0) if details else 0,
            "output_tokens": u.output_tokens if u else 0,
        }
        return ImageResult(model=self.model, png=base64.b64decode(resp.data[0].b64_json), usage=usage,
                           cost_usd=image_cost_usd(self.model, usage), latency_ms=latency, quality=quality, size=size)

    def moderate_image(self, png: bytes) -> ModerationResult:
        import base64
        t0 = time.perf_counter()
        url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        r = self._client.moderations.create(model=self.moderation_model,
                                            input=[{"type": "image_url", "image_url": {"url": url}}])
        res = r.results[0]
        cats = [k for k, v in res.categories.model_dump().items() if v]
        return ModerationResult(flagged=bool(res.flagged), categories=cats, model=self.moderation_model,
                                latency_ms=int((time.perf_counter() - t0) * 1000))


class FakeImageClient:
    """Test double: returns a PNG with realistic token usage; records calls (never the bytes).

    Modes (what the "model" does to image 1), for the region-control tests:
      faithful   recolour only the mask's transparent area; without a mask (the default since 2026-11-30), recolour the
                 whole person, as the live model re-renders it: the composite keeps only the region
      outfit     recolour the whole person (every non-background pixel) as well: outfit substitution (E-30)
      shift      faithful, then the whole picture moved by `shift_px`: misaligned output
      noop       return image 1 unchanged: the product was not applied
      blank      a flat grey picture (the pre-region-control fake)
      resize     faithful, returned at a different size
      overdraw   the product drawn a little past the mask edge (like a cap brim), in a colour unlike the photo
      regen      overdraw, and the rest of the person re-rendered differently (what the live model does): the case
                 where a wide soft edge shows both images at once, e.g. old hair through a new cap (E-33)
    `modes` gives one mode per call (e.g. ["shift", "faithful"] for retry tests); afterwards `mode` is used."""

    def __init__(self, model: str = "gpt-image-2.5-flare-2026-09-08", flag_input: bool = False,
                 flag_output: bool = False, mode: str = "faithful", modes: Optional[list] = None, shift_px: int = 40):
        self.model = model
        self.flag_input, self.flag_output = flag_input, flag_output
        self.mode, self.modes, self.shift_px = mode, list(modes or []), shift_px
        self.edit_calls: list[dict] = []
        self.moderation_calls = 0

    def edit(self, *, images, prompt, quality, size, safety_identifier, mask: Optional[bytes] = None) -> ImageResult:
        import io
        import numpy as np
        from PIL import Image, ImageChops
        mode = self.modes.pop(0) if self.modes else self.mode
        self.edit_calls.append({"n_images": len(images), "names": [n for n, _ in images], "prompt": prompt,
                                "quality": quality, "size": size, "safety_identifier": safety_identifier,
                                "sizes_px": [Image.open(io.BytesIO(b)).size for _, b in images],
                                "mask": mask is not None, "mode": mode})
        w, h = (int(x) for x in size.split("x"))
        person = Image.open(io.BytesIO(images[0][1])).convert("RGB").resize((w, h))
        arr = np.asarray(person, dtype=np.uint8).copy()
        product_rgb = np.array([28, 64, 150], dtype=np.uint8)
        if mode == "blank":
            arr[:] = (205, 208, 212)
        elif mode in ("overdraw", "regen") and mask is not None:
            a = np.asarray(Image.open(io.BytesIO(mask)).convert("RGBA").resize((w, h)))[..., 3]
            from PIL import ImageFilter
            grown = np.asarray(Image.fromarray(((a == 0) * 255).astype(np.uint8), "L")
                               .filter(ImageFilter.GaussianBlur(3))) > 6
            if mode == "regen":
                bg = np.asarray(Image.new("RGB", (w, h), (236, 236, 232)), dtype=np.int16)
                person_px = np.abs(arr.astype(np.int16) - bg).max(axis=2) > 20
                arr[person_px] = (arr[person_px] * 0.3 + np.array([200, 120, 60]) * 0.7).astype(np.uint8)
            arr[grown] = (20, 20, 24)
        elif mode in ("faithful", "shift", "resize", "outfit"):
            if mask is not None:
                a = np.asarray(Image.open(io.BytesIO(mask)).convert("RGBA").resize((w, h)))[..., 3]
                arr[a == 0] = product_rgb
            elif mode in ("faithful", "shift", "resize"):
                bg = np.asarray(Image.new("RGB", (w, h), (236, 236, 232)), dtype=np.int16)
                arr[np.abs(arr.astype(np.int16) - bg).max(axis=2) > 20] = product_rgb
            if mode == "outfit":
                bg = np.asarray(Image.new("RGB", (w, h), (236, 236, 232)), dtype=np.int16)
                person_px = np.abs(arr.astype(np.int16) - bg).max(axis=2) > 20
                arr[person_px] = (arr[person_px] * 0.4 + np.array([120, 30, 30]) * 0.6).astype(np.uint8)
        out_im = Image.fromarray(arr, "RGB")
        if mode == "shift":
            out_im = ImageChops.offset(out_im, self.shift_px, self.shift_px // 2)
        if mode == "resize":
            out_im = out_im.resize((w // 2, h // 2))
        buf = io.BytesIO()
        out_im.save(buf, format="PNG")
        usage = {"input_tokens": 3179, "input_text_tokens": 107, "input_image_tokens": 3072,
                 "output_tokens": 158 if quality == "low" else 640}
        return ImageResult(self.model, buf.getvalue(), usage, image_cost_usd(self.model, usage), 7, quality, size)

    def moderate_image(self, png: bytes) -> ModerationResult:
        self.moderation_calls += 1
        flagged = self.flag_input if self.moderation_calls == 1 else self.flag_output
        return ModerationResult(flagged=flagged, categories=["sexual"] if flagged else [],
                                model="omni-moderation-latest")
