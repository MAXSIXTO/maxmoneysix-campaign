#!/usr/bin/env python3
"""Hand-posting HTML page for the MAXMONEYSIX daily pack.

Standard library only. No network, no keys. The page shows the day's pack,
the pre-send gate result, download links for the CSV/Markdown/JSON files, and
one copy block per slot for X, Pinterest and the short video.
"""

from __future__ import annotations

import csv
import html
import io

STYLE = """
body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;max-width:1000px;margin:0 auto;padding:1rem;line-height:1.45;background:#0b0b0b;color:#f5e6b8}
h1{color:#e8c766;margin:0 0 .25rem}
h2{color:#e8c766;font-size:1.05rem;margin:0 0 .35rem}
a{color:#e8c766}
.sub{color:#c9b98a;margin:.25rem 0 .75rem}
.gate{padding:.7rem .9rem;border-radius:8px;margin:.75rem 0;font-weight:700}
.gate.ok{background:#12351a;border:1px solid #2d7a3d;color:#b9f0c2}
.gate.bad{background:#3a1412;border:1px solid #a33b34;color:#ffc9c2}
.gate ul{margin:.4rem 0 0;padding-left:1.2rem;font-weight:400}
.downloads{background:#151515;border:1px solid #5a4a1f;border-radius:8px;padding:.75rem .9rem;margin:.75rem 0}
.downloads a{display:inline-block;margin:.15rem .7rem .15rem 0;font-weight:600}
.steps{color:#d8c99c;font-size:.95rem}
.slot{background:#141414;border:1px solid #3d3316;border-radius:8px;padding:.85rem .9rem;margin:.9rem 0}
.meta{font-size:.88rem;color:#c9b98a;margin:.2rem 0 .5rem}
.block{margin:.45rem 0}
.row{display:flex;align-items:center;gap:.5rem;justify-content:space-between}
.block b{font-size:.9rem;color:#e8c766}
button{background:#3b2f12;color:#f5e6b8;border:1px solid #8a7330;border-radius:6px;padding:.3rem .65rem;font-weight:700;cursor:pointer;flex:0 0 auto}
button:active{background:#5a4a1f}
pre{white-space:pre-wrap;word-break:break-word;background:#0b0b0b;border:1px solid #333;border-radius:6px;padding:.5rem .6rem;margin:.25rem 0 0;font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:.9rem;color:#f5e6b8}
details{margin:.5rem 0 .1rem}
summary{cursor:pointer;color:#e8c766;font-weight:700}
ol.shots{margin:.35rem 0 .2rem;padding-left:1.2rem;font-size:.9rem;color:#d8c99c}
.small{font-size:.82rem;color:#a99b75}
"""

SCRIPT = """<script>
async function mm6copy(id, btn){
  const el = document.getElementById(id);
  if(!el){ return; }
  const text = el.innerText || el.textContent || "";
  try { await navigator.clipboard.writeText(text); }
  catch (e) {
    const range = document.createRange();
    range.selectNodeContents(el);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    try { document.execCommand("copy"); } catch (e2) {}
  }
  const old = btn.textContent;
  btn.textContent = "Copied";
  setTimeout(function(){ btn.textContent = old; }, 1200);
}
</script>"""

LINKS = [
    ("Full pack text (Markdown)", "md"),
    ("All posts CSV (X + Pinterest + video)", "csv"),
    ("X posts CSV only", "x.csv"),
    ("Pinterest pins CSV only", "pinterest.csv"),
    ("Video scripts and captions CSV only", "video.csv"),
    ("Full pack JSON", "json"),
]


SPLIT_FIELDS = {
    "x.csv": ["slot", "part", "post_at_utc", "product_id", "product_name", "text", "link", "image_url"],
    "pinterest.csv": ["slot", "part", "post_at_utc", "product_id", "product_name", "title", "description", "link", "image_url"],
    "video.csv": ["slot", "part", "post_at_utc", "product_id", "product_name", "title", "seconds", "script", "caption", "link", "image_url"],
}


def _split_row(item: dict, kind: str) -> dict:
    product = item.get("product") or {}
    common = {
        "slot": item.get("slot"), "part": item.get("part"),
        "post_at_utc": item.get("post_at_utc", ""),
        "product_id": product.get("id", ""), "product_name": product.get("name", ""),
        "link": product.get("link", ""), "image_url": product.get("image_url") or "",
    }
    if kind == "x.csv":
        return {**common, "text": item.get("x_post", "")}
    if kind == "pinterest.csv":
        pin = item.get("pinterest") or {}
        return {**common, "title": pin.get("title", ""), "description": pin.get("description", "")}
    video = item.get("video") or {}
    lines = video.get("spoken_lines") or [video.get("script", "")]
    return {
        **common, "title": video.get("title", ""), "seconds": video.get("seconds", ""),
        "script": " ".join(str(line) for line in lines),
        "caption": video.get("caption", ""),
    }


def split_csv(payload: dict, kind: str) -> str:
    """Return one platform's CSV text: one row per slot."""
    fields = SPLIT_FIELDS[kind]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for item in (payload.get("items") or []):
        if isinstance(item, dict):
            writer.writerow(_split_row(item, kind))
    return buffer.getvalue()


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def copy_box(label: str, text: str, box_id: str) -> str:
    return (
        f"<div class='block'><div class='row'><b>{esc(label)}</b>"
        f"<button type='button' onclick=\"mm6copy('{box_id}', this)\">Copy</button></div>"
        f"<pre id='{esc(box_id)}'>{esc(text)}</pre></div>"
    )


def _gate_html(gate: dict) -> str:
    checked = gate.get("checked", 0)
    if gate.get("ok"):
        return (
            f"<div class='gate ok'>Pre-send check: PASS — {esc(checked)} slots checked, "
            "0 failed. Every slot below passed.</div>"
        )
    failed = gate.get("failed", 0)
    rows = []
    for failure in (gate.get("failures") or [])[:20]:
        slot = failure.get("slot")
        detail = "; ".join(str(err) for err in (failure.get("errors") or []))
        where = f"Slot {slot}" if slot else "Pack"
        rows.append(f"<li>{esc(where)}: {esc(detail)}</li>")
    return (
        f"<div class='gate bad'>Pre-send check: FAILED — {esc(failed)} problem(s). "
        "Do not post until this is fixed.<ul>" + "".join(rows) + "</ul></div>"
    )


def _downloads(day: str) -> str:
    primary = []
    for label, kind in LINKS:
        url = f"/pack/latest.{kind}" if kind in ("md", "json", "csv") else f"/pack/latest-{kind}"
        primary.append(f"<a href='{esc(url)}'>{esc(label)}</a>")
    day_links = [
        f"<a href='/pack/{esc(day)}.md'>this day: Markdown</a>",
        f"<a href='/pack/{esc(day)}.csv'>all CSV</a>",
        f"<a href='/pack/{esc(day)}-x.csv'>X CSV</a>",
        f"<a href='/pack/{esc(day)}-pinterest.csv'>Pinterest CSV</a>",
        f"<a href='/pack/{esc(day)}-video.csv'>video CSV</a>",
        f"<a href='/pack/{esc(day)}.json'>JSON</a>",
    ]
    return (
        "<div class='downloads'><div><b>Download / open the files</b></div>"
        + "".join(primary)
        + f"<div class='small' style='margin-top:.4rem'>{' · '.join(day_links)}</div></div>"
    )


def _slot_html(item: dict) -> str:
    slot = item.get("slot", "")
    part = item.get("part", "")
    product = item.get("product") or {}
    lead = item.get("lead_actor") or {}
    second = item.get("second_actor") or {}
    pin = item.get("pinterest") or {}
    video = item.get("video") or {}
    link = str(product.get("link") or "")
    image = str(product.get("image_url") or "")
    post_at = str(item.get("post_at_utc") or "")
    shown_time = post_at[:16].replace("T", " ") + " UTC" if len(post_at) >= 16 else post_at
    meta = (
        f"Post at <b>{esc(shown_time)}</b> · Characters: {esc(lead.get('name', ''))} "
        f"+ {esc(second.get('name', ''))} · <a href='{esc(link)}' target='_blank' rel='noopener'>Product link</a>"
    )
    if image:
        meta += f" · <a href='{esc(image)}' target='_blank' rel='noopener'>Product photo</a>"

    x_post = str(item.get("x_post") or "")
    blocks = [
        f"<article class='slot' id='slot-{esc(slot)}'>",
        f"<h2>Slot {esc(slot)} · {esc(shown_time)} · PROHIBIDO Part {esc(part)} · {esc(product.get('name', ''))}</h2>",
        f"<div class='meta'>{meta}</div>",
        copy_box("X post", x_post, f"x-{slot}"),
        f"<div class='small'>X characters: {len(x_post)} / 280</div>",
        copy_box("Pinterest title", str(pin.get("title") or ""), f"pin-title-{slot}"),
        copy_box("Pinterest description", str(pin.get("description") or ""), f"pin-desc-{slot}"),
        f"<div class='small'>Pinterest link: <a href='{esc(pin.get('link', ''))}' target='_blank' rel='noopener'>{esc(pin.get('link', ''))}</a></div>",
        "<details><summary>Short video script and caption "
        f"({esc(video.get('seconds', ''))} seconds)</summary>",
        copy_box("Spoken script (no links in the video)", str(video.get("script") or ""), f"script-{slot}"),
        copy_box("Video caption", str(video.get("caption") or ""), f"caption-{slot}"),
        "<div class='small' style='margin-top:.4rem'><b>Shots</b></div>",
        "<ol class='shots'>",
    ]
    for shot in (video.get("shots") or []):
        text = (
            f"<b>{esc(shot.get('window', ''))}</b> — {esc(shot.get('visual', ''))} | "
            f"action: {esc(shot.get('action', ''))}"
        )
        if shot.get("on_screen"):
            text += f" | on screen: {esc(shot.get('on_screen'))}"
        if shot.get("image_url"):
            text += (
                f" | image: <a href='{esc(shot.get('image_url'))}' target='_blank' "
                "rel='noopener'>open</a>"
            )
        blocks.append(f"<li>{text}</li>")
    blocks += ["</ol>", "</details>", "</article>"]
    return "".join(blocks)


def render_pack_page(payload: dict, gate: dict, day: str | None = None) -> str:
    """Return the full hand-posting HTML page for one day's pack."""
    payload = payload or {}
    gate = gate or {}
    date_text = str(payload.get("date") or day or "")
    items = payload.get("items") or []
    slots = payload.get("slots") or len(items)
    parts = [item.get("part") for item in items if isinstance(item.get("part"), int)]
    first_part = parts[0] if parts else "?"
    last_part = parts[-1] if parts else "?"
    interval = round(1440 / slots) if slots else 0

    warnings = payload.get("warnings") or []
    warning_html = ""
    if warnings:
        warning_html = (
            "<div class='small'><b>Pending inputs:</b> "
            + esc("; ".join(str(w) for w in warnings))
            + "</div>"
        )

    body = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>MAXMONEYSIX daily pack — {esc(date_text)} — post by hand</title>",
        f"<style>{STYLE}</style></head><body>",
        f"<h1>MAXMONEYSIX daily pack — {esc(date_text)}</h1>",
        "<p class='sub'>Post by hand. YouTube upload is off on this service. "
        "Copy each block below, or open a CSV file and paste into your scheduler.</p>",
        _gate_html(gate),
        f"<p><b>{esc(slots)} slots</b> · {esc(slots * 3)} posts · PROHIBIDO Parts "
        f"{esc(first_part)}–{esc(last_part)} · one slot every {esc(interval)} minutes UTC</p>",
        warning_html,
        _downloads(date_text),
        "<div class='steps'><b>How to post by hand</b><ol>"
        "<li>Open the CSV for the platform you use, or copy a slot below.</li>"
        "<li>Post at the UTC time shown on the slot.</li>"
        "<li>Keep the #ad / Paid link disclosure and the lareina.homes link exactly as written.</li>"
        "<li>If you edit any text, run the pre-send check again before posting.</li>"
        "</ol></div>",
    ]
    body.extend(_slot_html(item) for item in items if isinstance(item, dict))
    body.append(SCRIPT)
    body.append("</body></html>")
    return "".join(body)
