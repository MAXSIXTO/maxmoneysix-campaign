#!/usr/bin/env python3
"""Build one day of MAXMONEYSIX LEGACY campaign content.

Standard library only. No network, no keys, no paid services.
Reads products.json and actors.json, then writes:
  queue/YYYY-MM-DD.json
  queue/YYYY-MM-DD.md

No Amazon links and no Gear Verdict links. Every link goes to the MAXMONEYSIX
store product page, or to the store home page when a product_url is missing.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
PRODUCTS_PATH = HERE / "products.json"
ACTORS_PATH = HERE / "actors.json"
OUT_DIR = HERE / "queue"
BAD_HOST_RE = re.compile(r"(?:amazon\.|amzn\.to|a\.co/|the-gear-verdict|tag=)", re.I)
ALLOWED_HOSTS = ("lareina.homes", "www.lareina.homes")
URL_RE = re.compile(r"https?://\S+")
WORDS_PER_SECOND = 2.5


def load_products(path: Path = PRODUCTS_PATH) -> dict:
    """Read products.json and merge any products-*.json part files next to it."""
    config = json.loads(path.read_text(encoding="utf-8"))
    products = list(config.get("products", []))
    for part in sorted(path.parent.glob("products-*.json")):
        try:
            extra = json.loads(part.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(extra, list):
            products.extend(extra)
    config["products"] = products
    return config


def load_actors(path: Path = ACTORS_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def pick_product(config: dict, day: date, product_id: str | None) -> dict:
    products = config.get("products", [])
    if not products:
        raise ValueError("products.json has no products")
    if product_id:
        for item in products:
            if item.get("id") == product_id:
                return item
        raise ValueError(f"Unknown product id: {product_id}")
    return products[(day.toordinal() - 1) % len(products)]


def pick_actor(config: dict, day: date, actor_id: str | None) -> dict:
    actors = config.get("actors", [])
    if not actors:
        raise ValueError("actors.json has no actors")
    if actor_id:
        for item in actors:
            if item.get("id") == actor_id:
                return item
        raise ValueError(f"Unknown actor id: {actor_id}")
    for item in actors:
        if item.get("id") == "maximo":
            return item
    return actors[0]


def product_link(product: dict, store_url: str) -> tuple[str, bool]:
    url = (product.get("product_url") or "").strip()
    host = (urlparse(url).hostname or "").lower()
    if url.startswith(("https://", "http://")) and host in ALLOWED_HOSTS:
        return url, True
    return store_url, False


def short_name(name: str, limit: int = 52) -> str:
    if len(name) <= limit:
        return name
    return name[:limit].rsplit(" ", 1)[0].rstrip(",;:- ")


def word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", text))


def build_x_post(product: dict, actor: dict, link: str) -> str:
    hook = f"{actor['name']} in {product['name']}."
    point = product["points"][0].rstrip(".")
    candidate = f"{hook} {point}. #ad {link}"
    while len(candidate) >= 280 and len(hook) > 40:
        hook = hook[: len(hook) - 8].rsplit(" ", 1)[0]
        candidate = f"{hook}. {point}. #ad {link}"
    if len(candidate) >= 280:
        candidate = f"{short_name(product['name'], 80)}. #ad {link}"
    if len(candidate) >= 280:
        candidate = f"MAXMONEYSIX LEGACY. #ad {link}"
    return candidate


def build_pinterest(product: dict, actor: dict, link: str) -> dict:
    title = f"{short_name(product['name'], 70)} | MAXMONEYSIX"
    if len(title) >= 100:
        title = f"{short_name(product['name'], 60)} | MAXMONEYSIX"
    description = (
        f"{actor['name']} styles the {product['name']} from MAXMONEYSIX LEGACY. "
        + " ".join(product["points"])
        + " Shop the piece on the MAXMONEYSIX store."
    )
    return {
        "title": title,
        "description": description,
        "points": list(product["points"]),
        "link": link,
        "image_url": product.get("image_url") or "",
        "actor_image_url": actor.get("image_url") or "",
    }


def build_video(product: dict, actor: dict, collection: str, link: str) -> dict:
    base = [
        f"This is the {product['name']} from MAXMONEYSIX {collection}.",
        f"{actor['name']} wears it with {actor['outfit_short']}.",
        product["points"][0],
        product["points"][1],
        f"Built for the hustle. This is MAXMONEYSIX {collection}.",
    ]
    extras = [
        "Check the product page for sizes and colors.",
        "Wear it. Own it. Repeat.",
        "Clean look. Strong statement.",
        "From the street to the spotlight.",
        "One shirt. One statement. Every day.",
        "Built for the hustle.",
    ]
    lines = list(base)
    cta = "Tap the link in the caption to shop. Paid link."
    idx = 0
    while idx < len(extras) and word_count(" ".join(lines + [cta])) / WORDS_PER_SECOND < 31:
        lines.append(extras[idx])
        idx += 1
    while len(lines) > 3 and word_count(" ".join(lines + [cta])) / WORDS_PER_SECOND > 44:
        lines.pop(-2 if len(lines) > 4 else -1)
    lines.append(cta)
    script = " ".join(lines)
    seconds = round(word_count(script) / WORDS_PER_SECOND)
    shots = [
        {"shot": 1, "visual": f"{actor['name']} in the MAXMONEYSIX LEGACY look wearing {product['name']}", "motion": f"{actor['name']} turns toward the camera, adjusts his hat and shifts his weight. Slow push-in.", "image_url": actor.get("image_url") or "", "on_screen": f"{actor['name']} x MAXMONEYSIX"},
        {"shot": 2, "visual": f"Product close-up: {product['name']}", "motion": "Cut to the shirt graphic. Quick zoom in on the chest print while the fabric moves.", "image_url": product.get("image_url") or "", "on_screen": product["name"]},
        {"shot": 3, "visual": "Full look and logo end card", "motion": f"Cut back to {actor['name']}. He nods once, then the MAXMONEYSIX logo and product link appear.", "image_url": product.get("image_url") or "", "on_screen": "MAXMONEYSIX LEGACY"},
    ]
    video_prompt = (
        f"Animated vertical 9:16 video. {actor['name']} wears {actor['outfit']} with the {product['name']} "
        f"from MAXMONEYSIX. Show natural movement, not a still photo. Slow camera push-in, fabric movement, "
        f"a confident turn and a nod. Keep the face and outfit consistent with the approved actor photo and product photo."
    )
    caption = (
        f"Paid link. {actor['name']} in the {product['name']} from MAXMONEYSIX {collection}. "
        f"Shop here: {link}"
    )
    return {
        "seconds": seconds,
        "spoken_lines": lines,
        "script": script,
        "shots": shots,
        "video_prompt": video_prompt,
        "caption": caption,
    }


def validate_day(day: dict) -> list[str]:
    errors: list[str] = []
    link = day["product"]["link"]
    if not (link.startswith("https://") or link.startswith("http://")):
        errors.append("product link must be a full https URL")
    elif (urlparse(link).hostname or "").lower() not in ALLOWED_HOSTS:
        errors.append("product link must go to the MAXMONEYSIX store (lareina.homes)")
    blob = json.dumps(day, ensure_ascii=True)
    if BAD_HOST_RE.search(blob):
        errors.append("MAXMONEYSIX campaign must not contain Amazon or Gear Verdict links or tags")
    x = day["x_post"]
    if len(x) >= 280:
        errors.append(f"X post is {len(x)} characters (must be under 280)")
    if "#ad" not in x.lower() and "paid link" not in x.lower():
        errors.append("X post needs an ad disclosure")
    if link not in x:
        errors.append("X post must contain the product link")
    pin = day["pinterest"]
    if len(pin["title"]) >= 100:
        errors.append(f"Pinterest title is {len(pin['title'])} characters (must be under 100)")
    if pin["link"] != link:
        errors.append("Pinterest link must match the product link")
    video = day["video"]
    if not (30 <= video["seconds"] <= 45):
        errors.append(f"video script is {video['seconds']} seconds (must be 30-45)")
    if URL_RE.search(video["script"]):
        errors.append("video spoken lines must not contain links")
    if "paid link" not in video["caption"].lower():
        errors.append("video caption must disclose 'paid link'")
    if link not in video["caption"]:
        errors.append("video caption must contain the product link")
    return errors


def render_markdown(day: dict) -> str:
    product = day["product"]
    actor = day["actor"]
    lines = [
        f"# MAXMONEYSIX daily campaign - {day['date']}",
        "",
        f"- Product: {product['name']}",
        f"- Actor: {actor['name']} ({actor['role']})",
        f"- Look: {actor['outfit']}",
        f"- Link used: {product['link']}" + (" (store home page; product URL pending)" if product["link_is_fallback"] else ""),
        f"- Product photo: {product.get('image_url') or 'PENDING'}",
        f"- Actor photo: {actor.get('image_url') or 'PENDING'}",
    ]
    trend = day.get("trend")
    if trend:
        lines.append(
            f"- Trend to copy: {trend.get('platform', '')} {trend.get('link', '')} "
            f"(score {trend.get('score', '')}) {trend.get('title', '')}".rstrip()
        )
    lines += [
        "",
        "## X / Twitter post",
        "",
        "```text",
        day["x_post"],
        "```",
        "",
        f"Characters: {len(day['x_post'])} / 280",
        "",
        "## Pinterest pin",
        "",
        f"Title ({len(day['pinterest']['title'])} / 100 characters):",
        "",
        "```text",
        day["pinterest"]["title"],
        "```",
        "",
        "Description:",
        "",
        "```text",
        day["pinterest"]["description"],
        "```",
        "",
        f"Link: {day['pinterest']['link']}",
        "",
        "## Short video (30-45 seconds)",
        "",
        f"Length: about {day['video']['seconds']} seconds spoken",
        "",
        "Spoken script (no links in the video):",
        "",
        "```text",
        "\n".join(day["video"]["spoken_lines"]),
        "```",
        "",
        "Shot list:",
        "",
    ]
    for shot in day["video"]["shots"]:
        lines.append(f"{shot['shot']}. {shot['visual']} | motion: {shot['motion']} | on screen: {shot['on_screen']} | image: {shot['image_url'] or 'PENDING'}")
    lines += ["", "Video prompt for an image-to-video tool:", "", "```text", day["video"]["video_prompt"], "```"]
    lines += [
        "",
        "Caption:",
        "",
        "```text",
        day["video"]["caption"],
        "```",
        "",
    ]
    if day.get("warnings"):
        lines += ["## Pending inputs", ""] + [f"- {w}" for w in day["warnings"]] + [""]
    lines += [
        "## Rules for this file",
        "",
        "- Links go to the MAXMONEYSIX store only.",
        "- No Amazon links, no Gear Verdict links, no other affiliate tags.",
        "- Paid link disclosure stays visible before any link or click.",
        "- Use only approved photos of Maximo and La Patrona.",
        "",
    ]
    return "\n".join(lines)


def build_day(day: date, product_id: str | None, actor_id: str | None) -> dict:
    products = load_products()
    actors = load_actors()
    store_url = products.get("store_url", "").rstrip("/") + "/"
    product = pick_product(products, day, product_id)
    actor = pick_actor(actors, day, actor_id)
    link, direct = product_link(product, store_url)
    payload = {
        "date": day.isoformat(),
        "brand": products.get("brand", "MAXMONEYSIX"),
        "collection": products.get("collection", "LEGACY STREETWEAR"),
        "product": {
            "id": product["id"],
            "name": product["name"],
            "product_url": product.get("product_url") or "",
            "image_url": product.get("image_url") or "",
            "points": list(product["points"]),
            "link": link,
            "link_is_fallback": not direct,
        },
        "actor": {
            "id": actor["id"],
            "name": actor["name"],
            "role": actor["role"],
            "outfit": actor["outfit"],
            "image_url": actor.get("image_url") or "",
        },
        "x_post": build_x_post(product, actor, link),
        "pinterest": build_pinterest(product, actor, link),
        "video": build_video(product, actor, products.get("collection", "LEGACY STREETWEAR"), link),
        "warnings": [],
    }
    warnings = []
    if not direct:
        warnings.append(f"Store product link missing for {product['id']}; using store home page {link}")
    if not payload["product"]["image_url"]:
        warnings.append(f"Product photo missing for {product['id']}")
    if not payload["actor"]["image_url"]:
        warnings.append(f"Actor photo missing for {actor['id']}")
    payload["warnings"] = warnings
    errors = validate_day(payload)
    if errors:
        raise ValueError("Queue validation failed:\n- " + "\n- ".join(errors))
    return payload


def write_day(payload: dict, out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = payload["date"]
    json_path = out_dir / f"{stem}.json"
    md_path = out_dir / f"{stem}.md"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(payload), encoding="utf-8")
    return json_path, md_path


def parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("date must be YYYY-MM-DD") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate one day of MAXMONEYSIX campaign content.")
    parser.add_argument("--date", type=parse_date, default=date.today())
    parser.add_argument("--product", help="product id from products.json (default: daily rotation)")
    parser.add_argument("--actor", help="actor id from actors.json: maximo or la-patrona (default: alternate)")
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)
    payload = build_day(args.date, args.product, args.actor)
    json_path, md_path = write_day(payload, args.out)
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")
    print(f"Date: {payload['date']} | product: {payload['product']['name']} | actor: {payload['actor']['name']} | link: {payload['product']['link']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
