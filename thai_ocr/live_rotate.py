"""Registered rotate-v2 decisions, validation, recovery and numeric cross-check."""
from collections import Counter
import html
import re

from . import scoring as ev

OVERRIDES = {"long_side": (512, 4096), "max_tokens": (1, 16384), "repetition_penalty": (1.0, 1.3),
             "overlap": (0.01, 0.4), "rotate": (0, 270)}


TAG = re.compile(r"<[^>]{0,200}>")


BREAK = re.compile(r"(?:\\n|\n|\r|</tr>|<br\s*/?>)+")


def attempt(config, rung=None):
    """The settings of one primary read: the base values, with one rung's changes when given."""
    step = {"rung": "first", "long_side": config["image"]["long_side"], "max_tokens": config["primary"]["max_tokens"],
            "repetition_penalty": None, "overlap": None, "rotate": 0}
    if rung:
        step.update({k: rung[k] for k in OVERRIDES if k in rung}, rung=rung["name"])
    step["calls"] = 1 if step["overlap"] is None else 2
    return step


def signature(step):
    """What makes two primary requests the same request."""
    return tuple(step.get(k) for k in ("long_side", "max_tokens", "repetition_penalty", "overlap", "rotate"))


def segments(text, min_chars):
    """The lines of a reply: split at line breaks, escaped line breaks and table rows. A piece with fewer than
    min_chars characters outside markup is dropped, so empty form rows and brackets are not counted."""
    pieces = (" ".join(piece.split()) for piece in BREAK.split(text))
    return [piece for piece in pieces if len(TAG.sub("", piece)) >= min_chars]


def repeated_share(text, min_chars=8):
    """Share of the characters that sit in a line already seen earlier in the same reply."""
    seen, total, repeated = set(), 0, 0
    for piece in segments(text, min_chars):
        total += len(piece)
        repeated += len(piece) if piece in seen else 0
        seen.add(piece)
    return repeated / total if total else 0.0


def identical_run(text, min_chars=8):
    """The longest run of identical lines, one straight after the other."""
    best = run = 0
    last = None
    for piece in segments(text, min_chars):
        run = run + 1 if piece == last else 1
        best, last = max(best, run), piece
    return best


def periodic_tail(text, window):
    """True when the last `window` characters are one unit repeated at least eight times."""
    if len(text) < window:
        return False
    tail = text[-window:]
    return any(tail[unit:] == tail[:-unit] for unit in range(1, window // 8 + 1))


def guard(text, fields, thresholds):
    """Content-free verdict on one reply. fields are the receipt fields of the reply (finish reason, token
    counts, stream cut). Repetition is measured on the layout text when the reply is valid layout JSON."""
    text = text if isinstance(text, str) else ""
    layout = ev.layout_text(text) if text.strip() else None
    body = text if layout is None else layout
    share = repeated_share(body, thresholds["min_segment_chars"])
    run = identical_run(body, thresholds["min_segment_chars"])
    tokens = fields.get("output_tokens") if fields.get("output_tokens") is not None else fields.get("stream_chunks")
    finish = fields.get("finish_reason")
    reasons = [name for name, failed in (
        ("no_text", not text.strip()),
        ("stream_cut", bool(fields.get("stream_cut"))),
        ("length_stop", finish in thresholds["fail_finish_reasons"]),
        ("not_finished", finish != "stop" and finish not in thresholds["fail_finish_reasons"]
         and not fields.get("stream_cut")),
        ("runaway_tokens", tokens is not None and tokens > thresholds["max_output_tokens"]),
        ("repeated_text", share > thresholds["max_repeated_share"]),
        ("identical_lines", run >= thresholds["max_identical_run"]),
        ("invalid_layout_json", bool(thresholds["require_layout_json"] and text.strip() and layout is None)),
        ("error_in_body", bool(fields.get("error_in_body")))) if failed]
    return {"ok": not reasons, "reasons": reasons, "repeated_share": round(share, 4), "identical_run": run}


def stitch(top, bottom, window=12, min_run_chars=6):
    """(text, overlap lines removed) for the two halves of one page. The halves share a strip of the page, so
    the end of the top text and the start of the bottom text repeat some lines. The longest run of equal lines
    in the last `window` lines of the top and the first `window` lines of the bottom is the seam, if it holds
    at least `min_run_chars` characters outside markup: the top is
    kept up to the end of that run and the bottom from just after it, which also drops a line cut in two at
    either edge. Of equal runs, the one that drops fewer lines wins. With no seam the halves are joined whole."""
    def lines(text):
        text = re.sub(r"(<tr\b)", r"\n\1", text).replace("</tr>", "</tr>\n")  # one table row per line
        return [line for line in text.split("\n") if line.strip()]

    first, second = lines(top), lines(bottom)
    tail, head = ["".join(line.split()) for line in first[-window:]], ["".join(line.split()) for line in second[:window]]
    weight = [len(TAG.sub("", line)) for line in tail]  # markup alone, such as </table>, is no seam
    best = None
    for i in range(len(tail)):
        for j in range(len(head)):
            size = 0
            while i + size < len(tail) and j + size < len(head) and tail[i + size] == head[j + size]:
                size += 1
            if size and sum(weight[i:i + size]) >= min_run_chars:
                rank = (size, -(len(tail) - i - size + j))
                if best is None or rank > best[0]:
                    best = (rank, len(first) - len(tail) + i + size, j + size, size)
    if best is None:
        return "\n".join(first + second), 0
    return "\n".join(first[:best[1]] + second[best[2]:]), best[3]


def numbers(text):
    """Digit runs and section identifiers, counted. Wrappers are removed as the scorer does and Thai digits are
    folded, but markup becomes a space and spaces are kept, so numbers in neighbouring cells stay apart."""
    text = text.strip()
    layout = ev.layout_text(text)
    text = TAG.sub(" ", html.unescape(ev.unwrap(text) if layout is None else layout))
    return Counter(re.findall(r"\d+(?:[.,/-]\d+)*", text.translate(ev.THAI_DIGITS)))


def cross_check(primary, second):
    """Numbers both readers output are confirmed; numbers only one outputs are flagged. Nothing is rewritten."""
    return {"confirmed": primary & second, "primary_only": primary - second, "second_only": second - primary}


def ladder(config, state):
    """The next primary read for a page, or None. state: {"hard": bool, "calls": calls sent for the page,
    "attempts": the steps already taken, each with "ok"}. A page stops at the first reply that passes the guard.
    A hard-type page skips the plain read when the config says so. A step is skipped when the same request was
    already sent or when it does not fit the calls left, keeping one call back for the second reader."""
    if any(step["ok"] for step in state["attempts"]):
        return None
    left = config["calls_per_page_cap"] - state["calls"] - (1 if config["second"]["enabled"] else 0)
    sent = {signature(step) for step in state["attempts"]}
    steps = [] if state["hard"] and config["hard_page_skips_plain_read"] else [attempt(config)]
    steps += [attempt(config, rung) for rung in config["retry_ladder"]]
    return next((step for step in steps if signature(step) not in sent and step["calls"] <= left), None)


def second_step(config, chosen):
    """The second reader's request. By default the plain page at the base size, as in every config up to
    rotate-v2. With second.turn_with_primary the page is turned as the primary read that passed turned it,
    at that read's size, so both models read the same image; a page read in halves is read whole, turned as
    the halves were. Decoding stays the second reader's own: its max_tokens, no repetition penalty."""
    step = dict(attempt(config), rung="second", max_tokens=config["second"]["max_tokens"])
    if config["second"].get("turn_with_primary") and chosen:
        step["rotate"] = chosen.get("rotate") or 0
        if chosen.get("overlap") is None:
            step["long_side"] = chosen["long_side"]
    return step


def stream_watch(config, role):
    """The rule that stops reading a stream: the guard's repetition signal, or the role's token limit."""
    cut, limit = config["stream_cut"], config[role]["guard"]["max_output_tokens"]

    def watch(text, chunks):
        if chunks > limit:
            return "token_limit"
        if identical_run(text, cut["min_segment_chars"]) >= cut["identical_run"]:
            return "identical_lines"
        return "periodic_tail" if periodic_tail(text, cut["periodic_tail_chars"]) else None

    return watch


def page_text(text):
    """The transcription a primary reply stands for: the layout elements' text, or the reply as it is."""
    layout = ev.layout_text(text)
    return text if layout is None else layout
