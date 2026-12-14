"""Self-contained, offline HTML from aggregate OCR measurements."""
from html import escape

from .metrics import NAMES


def _percent(rate):
    return f"{rate:.2%}" if rate is not None else "N/A"


def _time(seconds):
    if seconds < 60:
        return f"{seconds:.2f}s"
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes}m {seconds:02d}s"


def _usd(cost):
    if cost is None:
        return "Unmeasured"
    return f"${cost:.6f}" if 0 < cost < 0.01 else f"${cost:.2f}"


def _table(label, headings, rows):
    columns = "".join(f'<th scope="col">{escape(str(value))}</th>' for value in headings)
    body = []
    for title, *cells in rows:
        values = "".join(f"<td>{escape(str(value))}</td>" for value in cells)
        body.append(f'<tr><th scope="row">{escape(title)}</th>{values}</tr>')
    return (f'<div class="scroll" role="region" aria-label="{label}" tabindex="0">'
            f'<table><thead><tr>{columns}</tr></thead><tbody>{"".join(body)}</tbody></table></div>')


def _section(label, runs, measures):
    rows = [[title, *(value(run) for run in runs)] for title, value in measures]
    names = [r["name"] for r in runs]
    names = [f"Typhoon + Qwen ({n})" if n in ("Registered", "Optimized") else n for n in names]
    return _table(label, ["Measure", *names], rows)


def _recall(run):
    return 1 - run["missed"] / run["numbers"] if run["numbers"] else None


def _reliability(runs):
    table = _section("Reliability", runs, [
        ("Total pages", lambda r: r["pages"]),
        ("First-pass success", lambda r: r["first"]),
        ("Recovered", lambda r: r["success"] - r["first"]),
        ("Successful pages", lambda r: r["success"]),
        ("Failed pages", lambda r: r["pages"] - r["success"]),
        ("Reliability", lambda r: _percent(r["success"] / r["pages"])),
        ("API calls", lambda r: r["calls"]),
        ("Runtime", lambda r: _time(r["seconds"])),
        ("Cost (USD)", lambda r: _usd(r["cost_usd"])),
    ])
    failed = "".join(
        f'<li>{escape(r["name"])} · {escape(", ".join(map(str, r["failed_ids"])))}</li>'
        for r in runs if r.get("failed_ids")
    )
    detail = f'<details><summary>Failed page IDs</summary><ul>{failed}</ul></details>' if failed else ""
    return ('<section><small>Completion</small><h2>Document reliability</h2>'
            '<p>Share of pages with a transcription accepted after validation and recovery. '
            'A returned page can still contain errors.</p>' + table + detail +
            '<p class="note">Runtime includes retries. Missing internal GPU cost is unmeasured.</p></section>')


def _accuracy(runs):
    measures = [
        ("Pages evaluated", lambda r: r["pages"]),
        ("Pages returned", lambda r: r["success"]),
        ("Text accuracy", lambda r: _percent(1 - r["cer"])),
        ("Character error rate", lambda r: _percent(r["cer"])),
        ("Number recall", lambda r: _percent(_recall(r))),
        ("Number miss rate", lambda r: _percent(r["missed"] / r["numbers"] if r["numbers"] else None)),
        ("Numbers missed", lambda r: f'{r["missed"]:,} / {r["numbers"]:,}'),
        ("Reading-order-sensitive CER", lambda r: _percent(r["ordered_cer"])),
    ]
    if all("calls" in r and "seconds" in r for r in runs):
        measures.extend([
            ("API calls", lambda r: r["calls"]),
            ("Runtime", lambda r: _time(r["seconds"])),
            ("Cost (USD)", lambda r: _usd(r.get("cost_usd"))),
        ])
    table = _section("Accuracy", runs, measures)
    return ('<section><small>Human references</small><h2>ThaiOCRBench accuracy</h2>'
            '<p>Text accuracy is 100% minus character error rate (CER). The main score matches lines '
            'anywhere on the page. Ordered CER also penalizes changes in reading order.</p>' + table +
            '<p class="note">Number recall counts exact reference numbers in matched lines. '
            'Extra numbers and misplaced table cells can escape this measure. '
            'Confirm performance on fresh documents before generalizing.</p></section>')


def _summary(reliability, accuracy):
    internal = [r for r in reliability if r["name"] == "Typhoon" or r["name"].startswith("Typhoon R")]
    external = [r for r in reliability if r["name"] == "Gemini 3.5 Flash-Lite"]
    scores = {r["name"]: r for r in accuracy}
    rows, notes, headline = [], [], ""
    if internal and len(external) == 1 and all(r["pages"] == external[0]["pages"] for r in internal):
        gem = external[0]
        pages = gem["pages"]
        returned = sum(r["success"] for r in internal) / (pages * len(internal))
        elapsed = sum(r["seconds"] for r in internal) / len(internal)
        costs = [r["cost_usd"] for r in internal]
        cost = sum(costs) / len(costs) if None not in costs else None
        rows.append(("Reliability", returned, gem["success"] / pages, _percent, 1))
        rows.append((f"Runtime · {pages:,} pages", elapsed, gem["seconds"], _time, -1))
        rows.append(("USD per 1,000 pages", cost, gem["cost_usd"],
                     lambda v: _usd(v * 1000 / pages if v is not None else None), -1))
        if gem["seconds"] and elapsed > gem["seconds"]:
            headline = (f'<strong>{elapsed / gem["seconds"]:.2f}×</strong> '
                        'the throughput with Flash-Lite on the reliability workload.')
        notes.append(f'Reliability and mean runtime use Typhoon alone ({len(internal)} '
                     f'{"rounds" if len(internal) != 1 else "round"}). Cost is extrapolated from this workload.')
    qwen4 = scores.get(NAMES["optimized-qwen4"])
    opt = qwen4 or scores.get("Optimized")
    flash = scores.get(NAMES["flash-lite"])
    if opt and flash and opt["pages"] == flash["pages"] and opt["numbers"] == flash["numbers"]:
        rows.append(("Text accuracy", 1 - opt["cer"], 1 - flash["cer"], _percent, 1))
        rows.append(("Number recall", _recall(opt), _recall(flash), _percent, 1))
        notes.append("Accuracy uses optimized Typhoon + Qwen4." if qwen4 else "Accuracy uses optimized Typhoon + Qwen.")
        if internal:
            notes.append("These measurements do not establish end-to-end reliability for that two-model pipeline.")
    if not rows:
        return ""
    values = []
    for title, left, right, fmt, direction in rows:
        if left is None or right is None:
            leader = "Inconclusive"
        elif fmt(left) == fmt(right):
            leader = "Tie"
        else:
            leader = "Internal" if (left - right) * direction > 0 else "Flash-Lite"
        values.append((title, fmt(left), fmt(right), leader))
    values.append(("Processing", "Internal GPU", "External API", ""))
    table = _table("Executive summary", ["Dimension", "Token Factory", "Gemini 3.5 Flash-Lite", "Observed lead"], values)
    if headline:
        headline = f'<p class="highlight">{headline}</p>'
    return ('<section><small>At a glance</small><h2>Executive summary</h2>' + headline + table +
            '<p class="note">' + " ".join(notes) + '</p></section>')


_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f5f5ef;color:#163431;font:16px/1.5 system-ui,sans-serif}
main,header>div{max-width:1010px;margin:auto;padding:36px clamp(16px,5vw,52px)}
header{background:#103936;color:#fff;border-top:6px solid #b7eb99}
header p{color:#deeee7;margin-bottom:0}
header small{color:#b7eb99}
h1,h2{font:normal 42px/1.12 Georgia,serif;letter-spacing:-.03em;margin:10px 0 16px}
h1{font-size:clamp(34px,5vw,58px)}
h2{font-size:clamp(28px,4vw,38px)}
small{font-size:12px;color:#216557;font-weight:700;text-transform:uppercase;letter-spacing:.16em}
section{margin-bottom:40px;break-inside:avoid}
p{max-width:80ch}
.highlight strong{font-size:22px;color:#165a49}
.note,details{font-size:14px;color:#465f59}
.scroll{overflow:auto;border:1px solid #cad8cf;border-radius:10px;background:#fff}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:15px}
th,td{text-align:right;padding:12px 16px;min-width:118px}
th:first-child{text-align:left;min-width:160px}
thead{background:#dae9df}
tbody tr+tr{border-top:1px solid #dfe6e0}
tbody th{font-weight:500}
tbody tr:hover{background:#eaf6e5}
td:last-child{color:#185548;font-weight:600}
details{padding-top:12px;overflow-wrap:anywhere}
summary{cursor:pointer;font-weight:bold}
footer{border-top:1px solid #cad8cf;padding-top:16px;font-size:13px}
@media(max-width:620px){th,td{padding:10px;font-size:14px}th:first-child{position:sticky;left:0;background:#eef4ed;min-width:125px}}
@media print{header,body,header p,header small{color:#000;background:white}main,header>div{padding:8px}th,td{min-width:0;padding:5px;font-size:11px}.scroll{overflow:visible}section{margin-bottom:20px}}
"""


def render(data: dict) -> str:
    reliability, accuracy = data.get("reliability", []), data.get("accuracy", [])
    if not (reliability or accuracy) or any(r["pages"] <= 0 for r in reliability + accuracy):
        raise ValueError("Report needs at least one evaluated page per run.")
    title, source = escape(data["title"]), escape(data["source"])
    body = _summary(reliability, accuracy)
    if reliability:
        body += _reliability(reliability)
    if accuracy:
        body += _accuracy(accuracy)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{title}</title><style>{_STYLE}</style></head><body>'
            f'<header><div><small>UC012.9 &nbsp; / &nbsp; OCR benchmark</small>'
            f'<h1>{title}</h1><p>{source}</p></div></header>'
            f'<main>{body}<footer>UC012.9 · Thai document OCR</footer></main></body></html>')
