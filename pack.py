#!/usr/bin/env python3
"""High-volume daily pack for MAXMONEYSIX (Forbidden Narco Romance format).

Standard library only. No network. Builds N slots for one UTC day from the
same products.json and actors.json that campaign.py uses. Each slot carries:
  - one X post
  - one Pinterest pin
  - one 18-30 second short-video script, shot list, prompt and caption

Env:
  MM6_PACK_SLOTS   slots per day, default 12, max 120 (120 = 10x = 360 posts/day)
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import campaign

HERE = Path(__file__).resolve().parent
SERIES_START = date(2027, 1, 1)
DEFAULT_SLOTS = 12
MAX_SLOTS = 120
SIGNOFF = "You did not see this from me. The picks are on my page."
SIGNOFF_SHORT = "You did not see this from me."
ALLOWED_HOSTS = campaign.ALLOWED_HOSTS
CSV_FIELDS = [
    "slot", "part", "post_at_utc", "platform", "format", "product_id",
    "product_name", "actor", "title", "text", "link", "image_url",
]

HOOKS = [
    ("en", "Forbidden: one crown, two hands, one dark room."),
    ("en", "Forbidden: the piece they swore to leave behind."),
    ("en", "Forbidden: one look, one touch, then the door closes."),
    ("es", "Prohibido: una corona que pasa de mano en mano."),
    ("es", "Prohibido: lo que ella escondió bajo la chaqueta."),
    ("en", "Forbidden: the crown that was never meant for daylight."),
    ("en", "Forbidden: one crown hidden under a jacket."),
    ("en", "Forbidden: one glance that stayed a second too long."),
    ("es", "Prohibido: una mirada que nadie debió ver."),
    ("es", "Prohibido: la pieza que todos buscan de noche."),
]

ROMANCE_FULL = [
    "Two hands reach for the same crown. Nobody lets go first.",
    "{lead} and {second}: one glance across the room, one held breath. The piece stays between them.",
    "One look from {lead}. One step closer from {second}. The piece stays between them.",
    "{lead} holds the piece. {second} holds the look. Nobody speaks.",
    "One hand on the product. One hand on the door. A held breath.",
]
ROMANCE_SHORT = [
    "Two hands, one crown. One held breath.",
    "One look. One touch. The piece between them.",
    "One glance. One touch. Nobody moves.",
]

NARCO_FULL = [
    "A rival is watching from the door. There is always something to lose.",
    "Someone across the room already knows. Keep it out of sight.",
    "A warning in the mirror. Keep the crown close.",
    "The door opens behind them. They do not turn around.",
    "Headlights sweep the wall. Someone followed them home.",
    "A phone lights up in the dark. The warning is short.",
]
NARCO_SHORT = [
    "A rival is watching. Keep it close.",
    "A warning at the door. Keep it close.",
    "A door closes somewhere behind them.",
]

FILLERS = ["The crown stays on.", "Paid link in the caption."]


def slot_count(slots=None):
    if slots is None:
        raw = os.environ.get("MM6_PACK_SLOTS", str(DEFAULT_SLOTS))
        try:
            slots = int(raw)
        except (TypeError, ValueError):
            slots = DEFAULT_SLOTS
    return max(1, min(int(slots), MAX_SLOTS))


def post_time(day, index, slots):
    minutes = int(round(1440 * index / slots)) % 1440
    return f"{day.isoformat()}T{minutes // 60:02d}:{minutes % 60:02d}:00Z"


def series_part(day, index, slots):
    # Public series starts at Part 1 on SERIES_START. Earlier dates are preview
    # days and use the same first block so offline checks stay valid.
    return max(0, (day - SERIES_START).days) * slots + index + 1


def sentence(text):
    text = (text or "").strip()
    if not text:
        return ""
    return text if text[-1] in ".!?" else text + "."


def words(text):
    return campaign.word_count(text)


def fill(template, lead, second):
    return template.replace("{lead}", lead).replace("{second}", second)


def trim_name(name, limit):
    out = campaign.short_name(name, limit).rstrip("—–- ,;:")
    return out or name[:limit]


def pick_product(products, day, index, slots, product_id):
    if product_id:
        for item in products:
            if item.get("id") == product_id:
                return item
        raise ValueError(f"Unknown product id: {product_id}")
    return products[(day.toordinal() * slots + index) % len(products)]


def pick_actor(actors, day, index, actor_id):
    if actor_id:
        for item in actors:
            if item.get("id") == actor_id:
                lead = item
                break
        else:
            raise ValueError(f"Unknown actor id: {actor_id}")
    else:
        lead = actors[(day.toordinal() + index) % len(actors)]
    second = actors[(actors.index(lead) + 1) % len(actors)] if len(actors) > 1 else lead
    return lead, second


def build_script(product, lead, second, part, hook):
    name = trim_name(product["name"], 44)
    points = product.get("points") or [""]
    point = sentence(points[0])
    romance = fill(ROMANCE_FULL[part % len(ROMANCE_FULL)], lead["name"], second["name"])
    narco = fill(NARCO_FULL[part % len(NARCO_FULL)], lead["name"], second["name"])
    romance_short = fill(ROMANCE_SHORT[part % len(ROMANCE_SHORT)], lead["name"], second["name"])
    narco_short = fill(NARCO_SHORT[part % len(NARCO_SHORT)], lead["name"], second["name"])
    name_line = sentence(f"This is the {name}")
    proof_extra = "Made to order in the USA."
    lines = [line for line in [hook, name_line, romance, narco, point, proof_extra, SIGNOFF] if line]

    def seconds(items):
        return round(words(" ".join(items)) / campaign.WORDS_PER_SECOND)

    if seconds(lines) > 30:
        lines = [line for line in lines if line != proof_extra]
    if seconds(lines) > 30:
        lines = [line.replace(romance, romance_short) for line in lines]
        romance = romance_short
    if seconds(lines) > 30:
        lines = [line.replace(narco, narco_short) for line in lines]
        narco = narco_short
    if seconds(lines) > 30:
        lines = [line for line in lines if line != point]
    if seconds(lines) > 30:
        lines = [line for line in lines if line != name_line]
    for filler in FILLERS + [f"Part {part} of PROHIBIDO.", "Wear it. Own it."]:
        if 18 <= seconds(lines) <= 30:
            break
        candidate = lines[:-1] + [filler, lines[-1]]
        if seconds(candidate) <= 30:
            lines = candidate

    return {
        "seconds": seconds(lines),
        "spoken_lines": lines,
        "script": " ".join(lines),
        "romance": romance,
        "narco": narco,
        "point": point,
    }


def build_shots(product, lead, second, part, language, hook, lead_line, romance, narco, signoff):
    product_img = product.get("image_url") or ""
    lead_img = lead.get("image_url") or ""
    second_img = second.get("image_url") or ""
    word = "FORBIDDEN" if language == "en" else "PROHIBIDO"
    return [
        {"shot": 1, "window": "0.0-1.0s", "visual": "Product macro in motion, warm low light",
         "action": "Product in motion, unexplained. No logo, no face, no title card. Low bass hit on the cut.",
         "on_screen": "", "image_url": product_img},
        {"shot": 2, "window": "1.0-3.0s", "visual": f"{lead['name']} half in shadow, hands on the piece",
         "action": f"Whisper the forbidden line: \"{hook}\"",
         "on_screen": word, "image_url": lead_img},
        {"shot": 3, "window": "3.0-9.0s", "visual": f"{lead['name']} and {second['name']}, the product between them",
         "action": f"The pull: {romance}",
         "on_screen": lead_line, "image_url": second_img or product_img},
        {"shot": 4, "window": "9.0-16.0s", "visual": "The rival, the warning, the closing door",
         "action": f"The stake: {narco}",
         "on_screen": "WATCH THE DOOR", "image_url": lead_img or product_img},
        {"shot": 5, "window": "16.0-24.0s", "visual": f"The product doing its real job: {product['name']}",
         "action": "One clean, honest product shot. No effects over the print.",
         "on_screen": f"PROHIBIDO — Part {part}", "image_url": product_img},
        {"shot": 6, "window": "24.0-28.0s", "visual": "Wide. Backs turned. Product left in frame.",
         "action": f"Sign-off, word for word: \"{signoff}\"",
         "on_screen": signoff, "image_url": product_img},
    ]


def build_x_post(hook, product, part, link):
    name = trim_name(product["name"], 52)
    candidates = [
        f"{hook} PROHIBIDO — Part {part} — {name}. {SIGNOFF_SHORT} #ad {link}",
        f"{hook} {SIGNOFF_SHORT} #ad {link}",
        f"PROHIBIDO — Part {part}. {SIGNOFF_SHORT} #ad {link}",
    ]
    for candidate in candidates:
        if len(candidate) < 280:
            return candidate
    return candidates[-1]


def build_pin(hook, product, lead, second, part, link, romance, narco):
    title = f"PROHIBIDO — Part {part} — {trim_name(product['name'], 48)}"
    if len(title) >= 100:
        title = f"PROHIBIDO — Part {part} — {trim_name(product['name'], 36)}"
    point = sentence((product.get("points") or [""])[0])
    base = f"{hook} {romance} {narco} {point}".strip()
    candidates = [
        f"{base} {SIGNOFF} #ad",
        f"{hook} {romance} {SIGNOFF} #ad",
        f"{hook} {SIGNOFF} #ad",
    ]
    description = next((c for c in candidates if len(c) <= 500), candidates[-1][:500].rsplit(" ", 1)[0])
    return {
        "title": title, "description": description, "link": link,
        "image_url": product.get("image_url") or "", "paid_disclosure": "#ad",
    }


def build_caption(hook, product, part, link, romance, narco):
    title = f"PROHIBIDO — Part {part} — {product['name']}"
    candidates = [
        f"{title}. {hook} {romance} {narco} {SIGNOFF} Paid link. {link} #ad",
        f"{title}. {hook} {SIGNOFF} Paid link. {link} #ad",
        f"PROHIBIDO — Part {part}. {hook} {SIGNOFF} Paid link. {link} #ad",
    ]
    for candidate in candidates:
        if len(candidate) <= 2200:
            return candidate
    return candidates[-1]


def build_item(day, index, slots, product, lead, second, store_url):
    part = series_part(day, index, slots)
    language, hook = HOOKS[part % len(HOOKS)]
    link, direct = campaign.product_link(product, store_url)
    script = build_script(product, lead, second, part, hook)
    title = f"PROHIBIDO — Part {part} — {product['name']}"
    shots = build_shots(
        product, lead, second, part, language, hook,
        f"{lead['name']} x {second['name']}", script["romance"], script["narco"], SIGNOFF,
    )
    video_prompt = (
        f"Animated vertical 9:16 video, {script['seconds']} seconds, warm low light, close crops, no studio look. "
        f"Two characters: {lead['name']} and {second['name']}. The {product['name']} is in frame from the first second "
        f"and in every beat. First second: product in motion, no logo, no face, no title card. "
        f"First three seconds: spoken line \"{hook}\" with \"{'FORBIDDEN' if language == 'en' else 'PROHIBIDO'}\" on screen. "
        f"Then the two characters share one glance or touch, with the product between them. "
        f"Then a rival or warning at the door: keep it atmosphere, never a real cartel name, real insignia, real violence or a real person. "
        f"Then one clean product shot. Last frame: product in frame, sign-off \"{SIGNOFF}\". "
        f"Keep faces and outfits consistent with the approved actor photos and the product photo."
    )
    warnings = []
    if not direct:
        warnings.append(f"Store product link missing for {product['id']}; using store home page {link}")
    if not product.get("image_url"):
        warnings.append(f"Product photo missing for {product['id']}")
    if not lead.get("image_url"):
        warnings.append(f"Actor photo missing for {lead['id']}")
    if not second.get("image_url"):
        warnings.append(f"Actor photo missing for {second['id']}")
    return {
        "slot": index + 1,
        "part": part,
        "post_at_utc": post_time(day, index, slots),
        "hook": hook,
        "language": language,
        "product": {
            "id": product["id"], "name": product["name"],
            "product_url": product.get("product_url") or "",
            "image_url": product.get("image_url") or "",
            "points": list(product.get("points") or []),
            "link": link, "link_is_fallback": not direct,
        },
        "lead_actor": {"id": lead["id"], "name": lead["name"], "role": lead.get("role", ""),
                       "image_url": lead.get("image_url") or ""},
        "second_actor": {"id": second["id"], "name": second["name"], "role": second.get("role", ""),
                         "image_url": second.get("image_url") or ""},
        "x_post": build_x_post(hook, product, part, link),
        "pinterest": build_pin(hook, product, lead, second, part, link, script["romance"], script["narco"]),
        "video": {
            "title": title, "seconds": script["seconds"],
            "spoken_lines": script["spoken_lines"], "script": script["script"],
            "signoff": SIGNOFF, "shots": shots,
            "video_prompt": video_prompt,
            "caption": build_caption(hook, product, part, link, script["romance"], script["narco"]),
        },
        "warnings": warnings,
    }


def validate_item(item):
    errors = []
    link = item["product"]["link"]
    host = (urlparse(link).hostname or "").lower()
    if not link.startswith("https://") or host not in ALLOWED_HOSTS:
        errors.append("link must go to lareina.homes")
    blob = json.dumps(item, ensure_ascii=True)
    if campaign.BAD_HOST_RE.search(blob):
        errors.append("pack must not contain Amazon or Gear Verdict links or tags")
    if "$" in blob:
        errors.append("pack must not contain prices")
    text = item["x_post"]
    if len(text) >= 280:
        errors.append(f"X post is {len(text)} characters (must be under 280)")
    if "#ad" not in text.lower():
        errors.append("X post needs #ad")
    if text.count(link) != 1:
        errors.append("X post must contain the product link once")
    if not re.search(r"forbid|prohibid", text, re.I):
        errors.append("X post must carry the forbidden line")
    pin = item["pinterest"]
    if len(pin["title"]) >= 100:
        errors.append("Pinterest title must be under 100 characters")
    if len(pin["description"]) > 500:
        errors.append("Pinterest description must be at most 500 characters")
    if pin["link"] != link:
        errors.append("Pinterest link must match the product link")
    if not re.search(r"forbid|prohibid", pin["title"] + " " + pin["description"], re.I):
        errors.append("Pinterest pin must carry the forbidden line")
    video = item["video"]
    if not (18 <= video["seconds"] <= 30):
        errors.append(f"video script is {video['seconds']} seconds (must be 18-30)")
    if not (3 <= len(video["shots"]) <= 6):
        errors.append("video shot list must have 3 to 6 shots")
    if campaign.URL_RE.search(video["script"]):
        errors.append("video spoken lines must not contain links")
    if not re.search(r"forbid|prohibid", video["script"][:60], re.I):
        errors.append("video must open with the forbidden line")
    if SIGNOFF not in video["script"]:
        errors.append("video script must end with the exact sign-off")
    if SIGNOFF not in video["caption"]:
        errors.append("caption must carry the exact sign-off")
    if "paid link" not in video["caption"].lower():
        errors.append("video caption needs 'Paid link'")
    if video["caption"].count(link) != 1:
        errors.append("video caption must contain the product link once")
    if not re.search(r"forbid|prohibid", video["caption"], re.I):
        errors.append("video caption must carry the forbidden line")
    if item["part"] < 1:
        errors.append("series part must be positive")
    return errors


def build_pack(day, slots=None, product=None, actor=None):
    slots = slot_count(slots)
    products = campaign.load_products()
    actors = campaign.load_actors()
    items_list = products.get("products", [])
    actor_list = actors.get("actors", [])
    if not items_list:
        raise ValueError("products.json has no products")
    if not actor_list:
        raise ValueError("actors.json has no actors")
    store_url = products.get("store_url", "").rstrip("/") + "/"
    items = []
    for index in range(slots):
        chosen = pick_product(items_list, day, index, slots, product)
        lead, second = pick_actor(actor_list, day, index, actor)
        item = build_item(day, index, slots, chosen, lead, second, store_url)
        errors = validate_item(item)
        if errors:
            raise ValueError(f"Pack slot {index + 1} failed validation:\n- " + "\n- ".join(errors))
        items.append(item)
    parts = [item["part"] for item in items]
    if parts != list(range(parts[0], parts[0] + len(parts))):
        raise ValueError("series part numbers must be continuous")
    return {
        "date": day.isoformat(), "series": "PROHIBIDO",
        "series_start": SERIES_START.isoformat(), "slots": slots,
        "signoff": SIGNOFF,
        "warnings": sorted({w for item in items for w in item["warnings"]}),
        "items": items,
    }


def pack_markdown(payload):
    lines = [
        f"# MAXMONEYSIX daily pack — {payload['date']}", "",
        f"- Series: {payload['series']} (started {payload['series_start']})",
        f"- Slots: {payload['slots']} (every {round(1440 / payload['slots'])} minutes, UTC)",
        f"- Parts: {payload['items'][0]['part']}–{payload['items'][-1]['part']}",
        f"- Sign-off: {payload['signoff']}", "",
    ]
    if payload.get("warnings"):
        lines += ["## Pending inputs", ""] + [f"- {w}" for w in payload["warnings"]] + [""]
    lines += [
        "## Rules for every slot", "",
        "- \"Forbidden\" or \"Prohibido\" in the first three seconds, spoken and on screen.",
        "- Two characters, one moment of pull. The product is between them and in every beat.",
        "- A stake, a rival or a warning. Never a real cartel name, real insignia, real violence or a real person.",
        "- Links go to lareina.homes only. Paid link disclosure on every post.",
        "- Every number is the real series part number. No invented views, tests or claims.", "",
    ]
    for item in payload["items"]:
        product = item["product"]
        lead = item["lead_actor"]
        second = item["second_actor"]
        video = item["video"]
        lines += [
            f"## Slot {item['slot']} — {item['post_at_utc']} — PROHIBIDO Part {item['part']}", "",
            f"- Product: {product['name']}",
            f"- Characters: {lead['name']} and {second['name']}",
            f"- Hook: {item['hook']}",
            f"- Link used: {product['link']}" + (" (store home page; product URL pending)" if product["link_is_fallback"] else ""),
            f"- Product photo: {product.get('image_url') or 'PENDING'}", "",
            "### X / Twitter post", "", "```text", item["x_post"], "```", "",
            f"Characters: {len(item['x_post'])} / 280", "",
            "### Pinterest pin", "",
            f"Title ({len(item['pinterest']['title'])} / 100 characters):", "", "```text",
            item["pinterest"]["title"], "```", "", "Description:", "", "```text",
            item["pinterest"]["description"], "```", "", f"Link: {item['pinterest']['link']}", "",
            f"### Short video (18-30 seconds) — {video['title']}", "",
            f"Length: about {video['seconds']} seconds spoken", "",
            "Spoken script (no links in the video):", "", "```text",
            "\n".join(video["spoken_lines"]), "```", "", "Shot list:", "",
        ]
        for shot in video["shots"]:
            lines.append(
                f"{shot['shot']}. {shot['window']} — {shot['visual']} | action: {shot['action']} "
                f"| on screen: {shot['on_screen'] or '—'} | image: {shot['image_url'] or 'PENDING'}"
            )
        lines += [
            "", "Video prompt for an image-to-video tool:", "", "```text",
            video["video_prompt"], "```", "", "Caption:", "", "```text",
            video["caption"], "```", "",
        ]
    return "\n".join(lines)


def csv_rows(payload):
    rows = []
    for item in payload["items"]:
        product = item["product"]
        video = item["video"]
        common = {
            "slot": item["slot"], "part": item["part"], "post_at_utc": item["post_at_utc"],
            "product_id": product["id"], "product_name": product["name"],
            "actor": f"{item['lead_actor']['name']} + {item['second_actor']['name']}",
            "link": product["link"], "image_url": product.get("image_url") or "",
        }
        rows.append({**common, "platform": "x", "format": "post", "title": "", "text": item["x_post"]})
        rows.append({**common, "platform": "pinterest", "format": "pin",
                     "title": item["pinterest"]["title"], "text": item["pinterest"]["description"]})
        rows.append({**common, "platform": "video", "format": "short",
                     "title": video["title"], "text": video["caption"]})
    return rows


def write_pack(payload, out_dir=None):
    out_dir = Path(out_dir) if out_dir is not None else campaign.OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{payload['date']}.pack"
    json_path = out_dir / f"{stem}.json"
    md_path = out_dir / f"{stem}.md"
    csv_path = out_dir / f"{stem}.csv"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(pack_markdown(payload), encoding="utf-8")
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS, extrasaction="raise")
    writer.writeheader()
    writer.writerows(csv_rows(payload))
    csv_path.write_text(buffer.getvalue(), encoding="utf-8")
    return {"json": json_path, "md": md_path, "csv": csv_path}


def parse_date(value):
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("date must be YYYY-MM-DD") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build one day of the high-volume MAXMONEYSIX pack.")
    parser.add_argument("--date", type=parse_date, default=date.today())
    parser.add_argument("--slots", type=int, default=None)
    parser.add_argument("--product")
    parser.add_argument("--actor")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    payload = build_pack(args.date, args.slots, args.product, args.actor)
    paths = write_pack(payload, args.out)
    print(f"Wrote {paths['json']}")
    print(f"Wrote {paths['md']}")
    print(f"Wrote {paths['csv']}")
    print(f"Date: {payload['date']} | slots: {payload['slots']} | parts: {payload['items'][0]['part']}-{payload['items'][-1]['part']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
