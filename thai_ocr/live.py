"""One page in, transcription and content-free attempt metadata out.

The caller owns persistence, concurrency, global stop and call reservations.
"""
import base64
import hashlib
import json
import math
from pathlib import Path
import time
import urllib.request
from urllib.request import Request

from . import live_http as http
from . import live_render as render
from . import live_rotate as rotate
from . import merge, google


def _load(name, digest):
    data = (Path(__file__).resolve().parents[1] / "configs" / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Benchmark configuration changed.")
    return json.loads(data)


CONFIG = _load("live_rotate.json", "5ced6baeec3c92dc1b12888d0a06feaf511f0e3aa5d2002d38818ea937665476")
SETTINGS = _load("live_optimized.json", "f7a6d5743a7f73832fdd8ff7dce2f0fcdbf99841ed697ec712b99c5f64acc56c")
READERS = SETTINGS["readers"]
OPTIMIZED_READERS = {
    "optimized": READERS,
    "optimized-qwen4": {
        name: dict(spec, model="qwen4-35b-a3b") if spec["model"] == READERS["qwen"]["model"] else spec
        for name, spec in READERS.items()
    },
}
ROUTE = {"endpoint": "https://example.invalid/v1/chat/completions",
         "extra": {"chat_template_kwargs": {"enable_thinking": False}}}
PROMPTS = {CONFIG[r]["model"]: CONFIG[r]["prompt"] for r in ("primary", "second")}

MODEL = "google/gemini-3.5-flash-lite"
CANONICAL = MODEL + "-20260721"
PROVIDERS = ("Google", "Google AI Studio")
MAX_TOKENS = 8000
TIMEOUT = 180
PROMPT = (
    "Transcribe all visible text in reading order. Keep the original languages, digits, "
    "punctuation and line breaks. Include table cells, chart labels and values, headers "
    "and footers. Do not guess, translate or summarize. Return only the plain text."
)

GUARD = dict(CONFIG["primary"]["guard"], require_layout_json=False)


def lite_request(image, key):
    url = "data:image/jpeg;base64," + base64.b64encode(image).decode("ascii")
    parts = [{"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": PROMPT}]
    body = {
        "model": MODEL, "messages": [{"role": "user", "content": parts}],
        "stream": False, "temperature": 0, "max_tokens": MAX_TOKENS,
        "reasoning": {"effort": "minimal"},
        "provider": {"only": ["google-vertex", "google-ai-studio"], "allow_fallbacks": False,
                     "data_collection": "deny", "zdr": True},
    }
    return Request("https://openrouter.ai/api/v1/chat/completions", json.dumps(body).encode(),
                   headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                            "Accept": "application/json"}, method="POST")


def lite_read(image: bytes, key: str, direct=False) -> tuple[str, dict]:
    receipt = dict(model=MODEL, provider=None, cost_usd=None, input_tokens=None, output_tokens=None)
    try:
        if direct:
            status, body = google.generate(image, key, PROMPT, MAX_TOKENS, TIMEOUT)
        else:
            status, body = http.call(http.opener_for("openrouter"), lite_request(image, key), TIMEOUT)
    except http.Failure as error:
        transient = error.resume or error.status in (200, 408)
        return "", dict(receipt, state="retry" if transient else "stop", reason="request_failed",
                        http_status=error.status)

    text, fields = http.read_reply(body)
    usage = body.get("usage")
    cost = usage.get("cost") if isinstance(usage, dict) else None
    if type(cost) in (int, float) and 0 <= cost < math.inf:
        receipt["cost_usd"] = cost
    receipt.update(http_status=status, input_tokens=fields["input_tokens"], output_tokens=fields["output_tokens"])
    if fields["error_in_body"]:
        error = body.get("error")
        code = error.get("code") if isinstance(error, dict) else None
        transient = type(code) is int and (code in (408, 429) or 500 <= code < 600)
        return "", dict(receipt, state="retry" if transient else "stop", reason="provider_error")
    if (status != 200 or fields["served_model"] not in (MODEL, CANONICAL)
            or fields["served_provider"] not in PROVIDERS):
        return "", dict(receipt, state="stop", reason="unverified_route")
    receipt.update(model=fields["served_model"], provider=fields["served_provider"])
    if fields["finish_reason"] == "content_filter":
        return "", dict(receipt, state="failed", reason="content_filter")
    reasons = rotate.guard(text, fields, GUARD)["reasons"]
    if reasons:
        return "", dict(receipt, state="retry", reason=reasons[0])
    if rotate.periodic_tail(text, 256):
        return "", dict(receipt, state="retry", reason="repeated_tail")
    return text, dict(receipt, state="accepted", reason=None)


def rotate_request(config, role, step, image, key):
    """One chat-completions request to Token Factory. A rung changes max_tokens or adds repetition_penalty."""
    spec = config[role]["prompt"]
    words, order = spec["text"], spec["order"]
    picture = {"type": "image_url",
               "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(image).decode("ascii")}}
    words = {"type": "text", "text": words}
    body = {"model": config[role]["model"],
            "messages": [{"role": "user", "content": [picture, words] if order.startswith("image") else [words, picture]}],
            "temperature": config["temperature"], "max_tokens": step["max_tokens"], "stream": config["stream"]}
    if config["stream"] and config["stream_include_usage"]:
        body["stream_options"] = {"include_usage": True}
    if step.get("repetition_penalty") is not None:
        body["repetition_penalty"] = step["repetition_penalty"]
    body.update(json.loads(json.dumps(ROUTE["extra"])))
    return urllib.request.Request(ROUTE["endpoint"], json.dumps(body).encode(), method="POST", headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json",
        "Accept": "text/event-stream" if config["stream"] else "application/json"})


def prompt_for(reader):
    """The reader's prompt: a frozen step-5 prompt, with at most one line replaced, checked by digest."""
    spec = READERS[reader]["prompt"]
    if "same_as" in spec:
        return prompt_for(spec["same_as"])
    text = PROMPTS[spec["base"]]["text"]
    if "replace" in spec:
        if text.count(spec["replace"]) != 1:
            raise ValueError("The line to replace is not in the frozen prompt exactly once.")
        text = text.replace(spec["replace"], spec["with"])
    if hashlib.sha256(text.encode()).hexdigest() != spec["sha256"]:
        raise ValueError(f"The prompt of {reader} differs from its recorded digest.")
    return text


def usable(text, fields):
    """A reading counts when the reply finished normally and holds text."""
    return isinstance(text, str) and bool(text.strip()) and fields.get("finish_reason") == "stop"


def optimized_request(reader, image, key, *, readers=READERS):
    settings = readers[reader]
    picture = {"type": "image_url",
               "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(image).decode("ascii")}}
    body = {"model": settings["model"], "temperature": SETTINGS["temperature"], "max_tokens": settings["max_tokens"],
            "stream": False,
            "messages": [{"role": "user", "content": [picture, {"type": "text", "text": prompt_for(reader)}]}]}
    if settings.get("repetition_penalty") is not None:
        body["repetition_penalty"] = settings["repetition_penalty"]
    body.update(json.loads(json.dumps(ROUTE["extra"])))
    return urllib.request.Request(ROUTE["endpoint"], json.dumps(body).encode(), method="POST", headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json", "Accept": "application/json"})


def _hard(pdf):
    settings = CONFIG["page_type"]
    return (render.measure_pages(pdf, 1, [1], settings)[1] >= settings["hard_at"]
            and render.direction_pages(pdf, 1, [1], settings)[1] < settings["upright"]["upright_at"])


def _start(pdf):
    return {"hard": _hard(pdf), "calls": 0, "attempts": []}


def first_orientation(pdf):
    return rotate.ladder(CONFIG, _start(pdf))["rotate"]


def _lite(pdf, key, reserve, attempts, direct):
    step = rotate.ladder(CONFIG, _start(pdf))
    image = render.image_for(pdf, step, CONFIG["image"])
    for _ in range(2):
        reserve()
        started = time.monotonic()
        text, meta = lite_read(image, key, direct)
        meta.update(seconds=round(time.monotonic() - started, 3), rotate=step["rotate"])
        attempts.append(meta)
        if meta["state"] != "retry":
            return text
    return ""


def _token(request, model, reserve, attempts, *, role, step, part="whole"):
    opener = http.opener_for("token-factory")
    reserve()
    started = time.monotonic()
    meta = dict(model=model, cost_usd=None, state="failed", http_status=None, reader=role,
                part=part, rotate=step.get("rotate", 0), long_side=step["long_side"])
    attempts.append(meta)
    try:
        if role in ("primary", "second"):
            meta["rung"] = step["rung"]
            status, text, fields = http.call_stream(
                opener, request, CONFIG["timeout_seconds"], rotate.stream_watch(CONFIG, role),
                CONFIG["stream_cut"]["check_every_chunks"])
            reasons = rotate.guard(text, fields, CONFIG[role]["guard"])["reasons"]
        else:
            status, body = http.call(opener, request, SETTINGS["timeout_seconds"])
            text, fields = http.read_reply(body)
            reasons = [] if usable(text, fields) and not fields["error_in_body"] else ["not_usable"]
        meta.update(http_status=status, input_tokens=fields["input_tokens"], output_tokens=fields["output_tokens"])
        if status != 200 or fields["served_model"] not in (None, model):
            meta.update(state="stop", reason="unverified_route")
            raise http.Failure("Unverified route", status)
        if reasons:
            meta["reason"] = reasons[0]
            return None
        meta["state"] = "accepted"
        return text
    except http.Failure as error:
        meta["http_status"] = error.status
        if not error.resume:
            meta["state"] = "stop"
        raise
    finally:
        meta["seconds"] = round(time.monotonic() - started, 3)


def _registered(pdf, check, key, reserve, attempts):
    state = _start(pdf)
    # The original reliability run also kept one slot for Qwen, even when skipping the check.
    def read(role, step, part="whole"):
        image = render.image_for(pdf, step, CONFIG["image"], part)
        request = rotate_request(CONFIG, role, step, image, key)
        result = _token(request, CONFIG[role]["model"], reserve, attempts, role=role, step=step, part=part)
        state["calls"] += 1
        return result

    while (step := rotate.ladder(CONFIG, state)) is not None:
        parts = ("whole",) if step["overlap"] is None else ("top", "bottom")
        texts = []
        for part in parts:
            raw = read("primary", step, part)
            if raw is None:
                break
            texts.append(rotate.page_text(raw))
        if len(texts) < len(parts):
            state["attempts"].append(dict(step, ok=False))
            continue
        text = texts[0]
        if len(parts) == 2:
            stitch = CONFIG["stitch"]
            text, _ = rotate.stitch(*texts, stitch["window_lines"], stitch["min_run_chars"])
        if check:
            other = read("second", rotate.second_step(CONFIG, step))
            if other is not None:
                flags = rotate.cross_check(rotate.numbers(text), rotate.numbers(other))
                attempts[-1]["numbers"] = {k: sum(v.values()) for k, v in flags.items()}
        return text
    return ""


def _optimized(pdf, key, reserve, attempts, readers):
    images = {}

    def read(reader):
        spec = readers[reader]
        size = spec["long_side"]
        if size not in images:
            images[size] = render.image_for(pdf, spec, CONFIG["image"])
        request = optimized_request(reader, images[size], key, readers=readers)
        return _token(request, spec["model"], reserve, attempts, role=reader, step=spec)

    readings = {name: read(name) for name in ("typhoon", "qwen")}
    if readings["typhoon"] is None:
        return ""
    if merge.triggered(readings):
        for name in SETTINGS["trigger"]["extra_readers"]:
            readings[name] = read(name)
    return merge.assemble(readings)[0]


def recognize(pdf: Path, system: str, key: str, reserve, *, direct=False, attempts=None) -> tuple[str, list[dict]]:
    """Call reserve before each send. A reservation failure propagates to the batch owner."""
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise ValueError("Invalid OCR service key.")
    if attempts is None:
        attempts = []
    try:
        if system == "flash-lite":
            text = _lite(pdf, key, reserve, attempts, direct)
        elif system in OPTIMIZED_READERS:
            text = _optimized(pdf, key, reserve, attempts, OPTIMIZED_READERS[system])
        elif system in ("typhoon", "registered"):
            text = _registered(pdf, system == "registered", key, reserve, attempts)
        else:
            raise ValueError("Unknown OCR system.")
    except http.Failure:
        text = ""
    return text if text.strip() else "", attempts
