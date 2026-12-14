"""Order-fair page score for UC012 (ADR-0029): text is charged for wrong characters, not for reading order.

The older rule (ww_evalset.score_page) compares a page as one string, so a reader that takes a chart's values
or two columns in another order than the typist is charged for correct text, and it joins the numbers of
neighbouring key lines into one token. This rule:

  1. cleans the key and the output with the same canonical() as the older rule;
  2. takes each key line, longest first, and finds its best approximate occurrence anywhere in the output
     (Sellers' search, bit-parallel); the matched span is then masked so no output character is used twice;
  3. a line whose best match costs more than half its length is unmatched and costs its whole length;
  4. output characters left unmasked are extra text and cost one each.

  error           = (line edits + unmatched lines + extra characters) / key characters
  numbers, strict = a number of a key line is found only inside that line's matched span, in characters
                    no earlier line used
  order kept      = share of matched lines that keep the key's order (longest increasing run)

Deterministic, plain Python, no model. score_page() returns counts only.
"""
import bisect

import html
import json
import re
import unicodedata
from collections import Counter

OPTIONAL = re.compile(r"\[\[optional\]\](.*?)\[\[/optional\]\]", re.S)
THAI_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")
FOLD = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", "|": None})
MARKUP = [(re.compile(p, f), r) for p, f, r in (
    (r"^\s*```.*$", re.M, ""),                       # code fence lines
    (r"!\[[^\]]*\]\([^)]*\)", 0, ""),                # image placeholders
    (r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$", re.M, ""),  # Markdown table rules
    (r"<[^>]{1,200}>", 0, ""),                       # HTML tags
    (r"^\s*#{1,6}\s+", re.M, ""),                    # Markdown headings
    (r"\*\*|__", 0, ""),                             # Markdown bold
)]


def unwrap(text):
    """Decode a complete run of single-field {"text"|"natural_text": "..."} objects, else keep the text."""
    decoder, pieces, position = json.JSONDecoder(), [], 0
    while True:
        while position < len(text) and text[position] in " \t\r\n":
            position += 1
        if position == len(text):
            return "\n".join(pieces) if pieces else text
        try:
            obj, position = decoder.raw_decode(text, position)
        except ValueError:
            return text
        if not isinstance(obj, dict) or len(obj) != 1:
            return text
        key, value = next(iter(obj.items()))
        if key not in {"text", "natural_text"} or not isinstance(value, str) or not value.strip():
            return text
        pieces.append(value)


LAYOUT_FENCE = re.compile(r"```(?:json)?\s*\n(.*?)(?:\n```|$)", re.S)


def layout_text(text):
    """Typhoon OCR V2 output: a JSON list of {bbox, category, text} layout elements, usually in a ```json fence,
    or one JSON object holding only that list. Returns the text of every element in reading order, headers and
    footers included, joined by blank lines as the vendor's to_markdown does. None when the text is not that."""
    match = LAYOUT_FENCE.search(text)
    try:
        data = json.loads((match.group(1) if match else text).strip())
    except ValueError:
        return None
    if isinstance(data, dict) and len(data) == 1:
        data = next(iter(data.values()))
    if not isinstance(data, list) or not data or not all(
            isinstance(e, dict) and "bbox" in e and isinstance(e.get("text", ""), str) for e in data):
        return None
    return "\n\n".join(e["text"] for e in data if e.get("text"))


def canonical(text):
    """One rule for every model output and the key: remove wrappers and markup, fold Thai variants."""
    text = text.strip()
    layout = layout_text(text)
    text = unwrap(text) if layout is None else layout
    for pattern, replacement in MARKUP:
        text = pattern.sub(replacement, text)
    text = unicodedata.normalize("NFC", html.unescape(text))
    text = re.sub("\u0e4d([\u0e48-\u0e4b]?)\u0e32", "\\1\u0e33", text).replace("เเ", "แ")  # sara am forms
    text = re.sub(r"([่-๋])([ัิ-ฺ])", r"\2\1", text)  # vowel mark before tone mark
    text = text.translate(THAI_DIGITS).translate(FOLD)
    return "".join(c for c in text if not c.isspace() and unicodedata.category(c) != "Cf")


def edits(reference, prediction):
    """Levenshtein distance (Myers bit-parallel), fast enough for whole pages."""
    if not reference:
        return len(prediction)
    masks = {}
    for i, c in enumerate(reference):
        masks[c] = masks.get(c, 0) | (1 << i)
    size = len(reference)
    full, last, pv, mv, score = (1 << size) - 1, 1 << (size - 1), (1 << size) - 1, 0, size
    for c in prediction:
        eq = masks.get(c, 0)
        xv = eq | mv
        xh = (((eq & pv) + pv) ^ pv) | eq
        ph, mh = mv | ~(xh | pv), pv & xh
        score += bool(ph & last) - bool(mh & last)
        ph, mh = ((ph << 1) | 1) & full, (mh << 1) & full
        pv, mv = (mh | ~(xv | ph)) & full, ph & xv
    return score


def key_forms(label):
    """Canonical key with and without [[optional]] spans. [illegible] marks are dropped."""
    label = label.replace("[illegible]", "")
    return canonical(OPTIONAL.sub(r"\1", label)), canonical(OPTIONAL.sub("", label))


def critical(text):
    """Digit runs and section identifiers: the tokens a fluent model can silently get wrong."""
    return Counter(re.findall(r"\d+(?:[.,/-]\d+)*", text))


MASK = None  # a masked output position; it matches no character


def masks(pattern):
    table = {}
    for i, c in enumerate(pattern):
        table[c] = table.get(c, 0) | (1 << i)
    return table


def row(pattern, text, anchored):
    """Distance of pattern to text ending at each position 0..len(text) (Myers' bit-parallel rows).
    anchored: the match starts at position 0, so entry j is the distance to text[:j]. Otherwise it may
    start anywhere."""
    size = len(pattern)
    if not size:
        return list(range(len(text) + 1)) if anchored else [0] * (len(text) + 1)
    table, full, last = masks(pattern), (1 << size) - 1, 1 << (size - 1)
    pv, mv, score, out = full, 0, size, [size]
    carry = 1 if anchored else 0
    for c in text:
        eq = table.get(c, 0)
        xv = eq | mv
        xh = (((eq & pv) + pv) ^ pv) | eq
        ph, mh = mv | ~(xh | pv), pv & xh
        score += bool(ph & last) - bool(mh & last)
        ph, mh = ((ph << 1) | carry) & full, (mh << 1) & full
        pv, mv = (mh | ~(xv | ph)) & full, ph & xv
        out.append(score)
    return out


def find(pattern, text):
    """(distance, start, end) of the best approximate occurrence of pattern in text. Ties: the earliest end,
    then the longest span."""
    ends = row(pattern, text, False)
    distance = min(ends)
    end = ends.index(distance)
    window = text[max(0, end - len(pattern) - distance):end][::-1]
    back = row(pattern[::-1], window, True)
    best = min(back)
    length = max(j for j, value in enumerate(back) if value == best)
    return distance, end - length, end


def key_lines(key):
    return [line for line in (key_forms(raw)[0] for raw in key.splitlines()) if line]


def score_page(key, output):
    """Character and reference number counts for one page."""
    lines = key_lines(key)
    if not lines:
        raise ValueError("Empty answer key")
    text = list(canonical(output))
    line_edits = unmatched = found = wanted_total = 0
    starts = {}
    for index, line in sorted(enumerate(lines), key=lambda item: (-len(item[1]), item[0])):
        wanted = critical(line)
        wanted_total += sum(wanted.values())
        distance, start, end = find(line, text) if text else (len(line), 0, 0)
        if 2 * distance > len(line):
            line_edits += len(line)
            unmatched += 1
            continue
        line_edits += distance
        # only characters no earlier line used: a masked position counts as a break, never as a digit
        span = "".join(c if c is not MASK else "\0" for c in text[start:end])
        found += sum((wanted & critical(span)).values())
        starts[index] = start
        text[start:end] = [MASK] * (end - start)
    extra = sum(c is not MASK for c in text)
    tails = []
    for index in sorted(starts):
        at = bisect.bisect_left(tails, starts[index])
        tails[at:at + 1] = [starts[index]]
    return {"reference_characters": sum(len(line) for line in lines), "edits": line_edits + extra,
            "line_edits": line_edits, "extra": extra, "lines": len(lines), "unmatched": unmatched,
            "matched": len(starts), "in_order": len(tails), "critical": wanted_total, "critical_found": found}
