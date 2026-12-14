"""Read-only adapter for the private UC012.9 archive. No model access."""
import hashlib
import json
from . import merge
from .datasets import _directory, _present
from .metrics import GEMINI, accuracy, reliability

WW_IDS = "458db4e0b6a3b02d6e98185dacfa69064a3c75a5147c22c50473ff762ebba8cb"
PUBLIC_SET = "44763683215f46b1df00cfc0adcf90683943033a50568b46792ff0d1d84a599c"


def check(condition, message):
    if not condition:
        raise ValueError("Evidence mismatch: " + message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    check(path.parent.is_dir(), "missing folder")
    _directory(path.parent)
    check(_present(path), "missing file")
    return path.read_bytes()


def load(path):
    return json.loads(read(path))


def text(path, lite=False):
    rec = load(path)
    check(rec["page"] == path.stem, "page ID")
    if lite:
        attempts = rec["attempts"]
        check(1 <= len(attempts) <= 2 and all(
            a["model"] == "google/gemini-3.5-flash-lite" and a["provider"] == "Google"
            for a in attempts), "Gemini attempts")
        check(rec["state"] in ("returned", "failed") and
              (rec["state"] == "returned") == (attempts[-1]["state"] == "accepted"), "Gemini state")
    else:
        check(rec["state"] in ("text_ready", "complete", "no_transcription")
              and len(rec["attempts"]) + (rec.get("second_read") in ("ok", "guard_failed")) == rec["calls"], "Typhoon state or count")
    if rec["state"] in ("failed", "no_transcription"):
        check(not _present(path.with_suffix(".txt")), "unexpected transcription")
        return rec, ""
    raw = read(path.with_suffix(".txt"))
    value = raw.decode()
    check(value.strip() and (digest(raw) == rec["text_sha256"] if lite else
                             len(value) == rec["transcription_characters"]), "transcription")
    return rec, value


def ww(root, name):
    lite = name == GEMINI
    paths = sorted((root / "pages").glob("*.json"))
    check(digest("\n".join(p.stem for p in paths).encode()) == WW_IDS, "679 WW pages")
    records = []
    for path in paths:
        rec, value = text(path, lite)
        records.append(dict(page=path.stem, ok=bool(value), attempts=rec["attempts"]))
    if lite:
        duration = load(root / "session.json")["wall_seconds"]
    else:
        session, = load(root / "fast-runs.json")
        check(session["calls"] == sum(len(r["attempts"]) for r in records), "session calls")
        duration = session["total_wall_seconds"]
    result = reliability(name, records, duration)
    result.pop("failed_ids")  # The shareable baseline contains aggregates only.
    return result


def reassemble(folder, pid):
    readings = {}
    for path in sorted((folder / "calls" / pid).glob("*.json")):
        a = load(path)
        model = "typhoon-ocr2-2b" if path.stem.startswith("typhoon") else "qwen3.8-27b-fp8"
        check(a["page"] == pid and a["reader"] == path.stem and a["model"] == a["served_model"] == model
              and a["state"] in ("complete", "not_usable"), "optimized receipt")
        readings[path.stem] = read(path.with_suffix(".txt")).decode() if a["state"] == "complete" else None
    check({"typhoon", "qwen"} <= readings.keys(), "missing initial reads")
    value, info = merge.assemble(readings)
    required = set(merge.ORDER if info["triggered"] else ("typhoon", "qwen"))
    check(set(readings) == required, "recovery reads")
    page = load(folder / "pages" / (pid + ".json"))
    check(page["page"] == pid and page["state"] == "complete"
          and value == read(folder / "pages" / (pid + ".txt")).decode(), "optimized assembly")
    return value


def public(root):
    pages = [p for p in load(root / "pages.json")["pages"] if p["document"] == "tocr"]
    rows = [(p["id"], p["sha256"], p["key_sha256"]) for p in pages]
    check(len(rows) == 197 and digest(json.dumps(rows, separators=(",", ":")).encode()) == PUBLIC_SET,
          "ThaiOCRBench release")
    pairs = {"Registered": [], "Optimized": [], GEMINI: []}
    for pid, pdf_sha, key_sha in rows:
        key = read(root / "keys" / (pid + ".txt"))
        check(digest(key) == key_sha and digest(read(root / "pages" / (pid + ".pdf"))) == pdf_sha,
              "key or input")
        file = pid + ".json"
        pairs["Registered"].append((key.decode(), text(root / "pipeline/runs/rotate-v2-general/pages" / file)[1]))
        pairs["Optimized"].append((key.decode(), reassemble(root / "exp-12.1", pid)))
        pairs[GEMINI].append((key.decode(), text(root / "uc0129-thaiocrbench-lite/pages" / file, True)[1]))
    return [accuracy(name, rows) for name, rows in pairs.items()]


def replay(root):
    runs = root / "ww-fullrun-v1/runs"
    return dict(title="Thai OCR benchmark",
                source="Saved UC012.9 runs · Gemini via OpenRouter · WW (679 pages) and ThaiOCRBench (197 pages). "
                       "Optimized rules were tuned on part of this benchmark. These are separate experiments.",
                reliability=[ww(runs / "uc0129-typhoon", "Typhoon R1"),
                             ww(runs / "uc0129-typhoon-round2", "Typhoon R2"),
                             ww(root / "ww-devset-v1/uc0129-flash-lite", GEMINI)],
                accuracy=public(root / "general-v1"))
