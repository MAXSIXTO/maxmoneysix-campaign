"""YouTube title/tags/description engine — pools ported verbatim from the
MAXMONEYSIX HUSTLE BOT (type x vibe hooks, bodies, CTAs, hashtag system).

Pure stdlib. build_metadata(payload, rot) returns:
  title       <=100 chars, hook-led, ends with #shorts
  tags        plain keyword list for the YouTube API (<=500 chars total)
  hashtags    #tags for the description (<=12)
  description hook + body + product/price + CTA + Paid link + hashtags (<=5000 bytes)
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
PRODUCTS_PATH = HERE / "products.json"

# ── content pools (HUSTLE BOT) ────────────────────────────────────────────

HOOKS: dict[str, dict[str, list[str]]] = {
    "hoodie": {
        "street": [
            "This hoodie doesn't ask for respect. It commands it.",
            "Built for the ones who rep their block and never apologize for it.",
            "Not for everyone. Exactly the point.",
            "They'll ask where you got it. You already know the answer.",
            "Wear your roots like armor.",
            "Crown energy. No explanation needed.",
        ],
        "luxury": [
            "Premium feel. Premium price. Zero apology.",
            "Soft as ambition. Heavy as where you're going.",
            "Because luxury shouldn't require you to leave the block.",
            "Gold doesn't need to be loud. It just needs to be real.",
            "The quality speaks. You don't have to.",
            "This is what winning feels like from the inside out.",
        ],
        "authentic": [
            "Real culture. Real fleece. No costume.",
            "Chicano pride on a premium blank. Can't get more real.",
            "Built from the neighborhood up.",
            "This is what you're from. Wear it.",
            "Made for the ones who carry their culture everywhere.",
            "Your story. Your colors. Your hoodie.",
        ],
        "funny": [
            "People will ask where you got it. Be ready.",
            "Warning: this hoodie causes unsolicited compliments.",
            "It's giving main character energy and we're here for it.",
            "Soft enough for Sunday. Hard enough for Monday.",
            "The hoodie did the work. You just showed up.",
            "May cause excessive comfort and inability to take it off.",
        ],
    },
    "tee": {
        "street": [
            "The graphic says what you already know about yourself.",
            "Every block has a culture. This one has a logo.",
            "Bred different. Dressed different.",
            "This ain't fashion — it's a flag.",
            "Statement pieces for people who don't need to make statements.",
            "Real culture. Soft cotton. No apology.",
        ],
        "luxury": [
            "Soft cotton. Hard statement. That's premium streetwear.",
            "A tee this clean deserves a price tag that matches.",
            "Simple outside. Everything inside.",
            "The fit that makes the whole fit.",
            "Premium graphic. Premium blank. No compromise.",
            "Luxury doesn't have to be loud. This tee already knows that.",
        ],
        "authentic": [
            "Soft cotton. Hard truth.",
            "Chicano streetwear that honors where you came from.",
            "This isn't merch. It's identity.",
            "Your city. Your story. Your tee.",
            "Cultura. No costume.",
            "Born from the block. Built for the world.",
        ],
        "funny": [
            "It's just a tee. Except it slaps.",
            "Comfort level: unbothered and looking good.",
            "People keep asking if this is limited edition. (It is.)",
            "Zero effort. Maximum compliments. You're welcome.",
            "Your other tees are jealous. Good.",
            "A tee that out-dresses your whole wardrobe. Sorry not sorry.",
        ],
    },
    "accessory": {
        "street": [
            "The detail that makes the whole fit.",
            "It's the little things that separate the real ones.",
            "Small piece. Loud statement.",
            "Crown energy in every detail.",
            "The finishing touch that started it all.",
            "Real ones notice the details.",
        ],
        "luxury": [
            "Premium in the details. Always.",
            "Because the right accessory changes everything.",
            "Quality you can feel. Style you can't ignore.",
            "The piece that makes people look twice.",
            "Small upgrade. Massive difference.",
            "Luxury lives in the details.",
        ],
        "authentic": [
            "Cultura in every detail.",
            "Real craft. Real culture. Real you.",
            "Authentic down to the last stitch.",
            "Made with intention. Worn with purpose.",
            "The real ones notice the details.",
            "This is what pride looks like.",
        ],
        "funny": [
            "You didn't need it. Until you saw it.",
            "The accessory your outfit has been waiting for.",
            "Impulse buy? No. Essential purchase? Yes.",
            "It was calling your name. You answered correctly.",
            "Now your whole fit makes sense.",
            "Your wallet said no. Your fit said yes. Your fit was right.",
        ],
    },
    "other": {
        "street": [
            "Built different. Priced right. Period.",
            "The real ones already know.",
            "From the block to your hands.",
            "Rep it or step.",
            "Made for the ones who never settled.",
            "Crown energy. No explanation needed.",
        ],
        "luxury": [
            "Premium is a standard, not a price point.",
            "Quality that justifies every dollar.",
            "Because you don't compromise anymore.",
            "No settling. Not now.",
            "This is what earning it looks like.",
            "Built for the ones who've been there.",
        ],
        "authentic": [
            "Made with intention. Sold with pride.",
            "Real product. Real culture. No hype.",
            "Born from the culture. Built for the people.",
            "Every detail matters when it's authentic.",
            "This is the real one.",
            "Culture you can hold.",
        ],
        "funny": [
            "You needed this more than you knew.",
            "Trust the process. Buy the thing.",
            "One purchase away from being that person.",
            "It found you. Accept it.",
            "Logic said no. Vibes said yes. Vibes win.",
            "Your past self would be proud. Your future self will be grateful.",
        ],
    },
}

BODY: dict[str, dict[str, list[str]]] = {
    "hoodie": {
        "street": [
            "Heavyweight fleece. Crown energy. Street identity in every stitch.\nThis isn't merch. It's proof.",
            "Black + gold because that's the only color story that matters.\nLimited drops. Real culture.",
            "Barrio bred doesn't mean you stay there. It means you carry it with you.\nWear the proof.",
            "Built for the ones who put in the work before anyone was watching.\nNow everyone's watching.",
        ],
        "luxury": [
            "Premium fleece. Impeccable detail. Zero compromise.\nBecause luxury should feel like where you're going, not where you've been.",
            "Soft as ambition. Built like the person wearing it.\nThis is what premium streetwear is supposed to feel like.",
            "Heavyweight. Warm. Perfect.\nFor the ones who've earned the right to expect this.",
            "The hoodie that matches your energy.\nFinally.",
        ],
        "authentic": [
            "Premium blank — the same quality the big brands use.\nReal culture. Real design. No middleman.",
            "Gold detail. Black canvas. The neighborhood that made you — elevated.\nWear it loud. Wear it proud.",
            "Made for the ones who carry their culture everywhere.\nThis is what authentic streetwear looks like.",
            "From the block to the brand.\nThis is what that journey looks like.",
        ],
        "funny": [
            "Warning: hoodie so comfortable you will cancel plans to stay home in it.\nDon't say we didn't warn you.",
            "Your couch, your car, your corner store — this hoodie goes everywhere.\nAnd it looks better than your other ones.",
            "Soft enough to sleep in. Fresh enough to flex in.\nPick both. That's the point.",
            "The hoodie that makes people ask if you're a designer.\nYou: 'I know a guy.'",
        ],
    },
    "tee": {
        "street": [
            "Street-level confidence. Crown energy.\nA graphic that speaks before you do.",
            "The tee that does the talking for you.\nReal culture. Real cotton. Real clean.",
            "Statement piece for the ones who don't need to make statements.\nThe fit says it all.",
            "Your block. Your story. Your graphic.\nPremium quality that matches the culture.",
        ],
        "luxury": [
            "Smoothest tee in the game.\nA graphic worth the price — finally.",
            "Simple outside. Everything inside.\nThis is what a quality tee is supposed to feel like.",
            "The tee your entire wardrobe was waiting for.\nPremium blank. Perfect fit. No apology.",
            "Luxury doesn't have to announce itself.\nThis tee already knows that.",
        ],
        "authentic": [
            "Premium blank — the smoothest tee in the game.\nReal culture. Real design. No middleman.",
            "Streetwear that honors where you came from.\nPremium fit. Authentic origin. No costume energy.",
            "Street-level. Crown energy.\nBecause cultura deserves premium fabric.",
            "Born from the culture. Worn by the culture.\nThis is the real one.",
        ],
        "funny": [
            "Warning: tee so fresh you will wear it four days in a row.\nWe will not judge you.",
            "People keep asking where you got it.\nYou've decided to make them work for that information.",
            "Soft enough to wear to bed. Fresh enough to wear to the interview.\nWe're not giving advice. We're just saying.",
            "Your other tees are jealous.\nGood.",
        ],
    },
    "accessory": {
        "street": [
            "Crown energy in the details.\nThe piece that pulls it all together.",
            "Real ones notice the finishing touches.\nThis is one of them.",
            "Small upgrade. Massive difference.\nThat's the philosophy.",
            "The detail that separates the real ones from the rest.",
        ],
        "luxury": [
            "Luxury lives in the details.\nThis is one of the details that matters.",
            "Premium craft. Street roots.\nThe accessory that changes everything.",
            "Quality you can feel.\nStyle you can't ignore.",
            "The piece that makes the look.\nEvery time.",
        ],
        "authentic": [
            "Made with intention. Worn with purpose.\nThis is what real culture looks like in the details.",
            "Authentic craft. Authentic culture.\nThe real ones know the difference.",
            "Cultura in every stitch, every detail, every choice.\nThis is that.",
            "Real craft. Real design. No shortcuts.",
        ],
        "funny": [
            "You didn't know you needed this.\nYour outfit did.",
            "The piece that makes people think you have a whole team dressing you.\n(You don't. This is just that good.)",
            "Impulse buy? Nah.\nIntelligent investment in your aesthetic.",
            "Your future self is already wearing this.\nCatch up.",
        ],
    },
    "other": {
        "street": [
            "Built different. Made for the ones who move different.\nCrown energy in everything.",
            "From the block. For the block.\nThis is what hustle looks like.",
            "Real product. Real purpose.\nNo hype required.",
            "Made for the ones who don't wait for permission.",
        ],
        "luxury": [
            "Premium quality. Street roots.\nThis is what you've been looking for.",
            "No compromise. No apology.\nJust quality that matches your standards.",
            "Built for the ones who've earned the right to expect premium.\nThis is premium.",
            "You've leveled up. Your products should too.",
        ],
        "authentic": [
            "Made with intention. Built with pride.\nThis is what authentic looks like.",
            "Real culture. Real craft.\nNo shortcuts, no substitutes.",
            "Born from the culture. Built for the people.\nThis is the real one.",
            "Every detail tells the story.\nThis product is the story.",
        ],
        "funny": [
            "Your wallet said no.\nYour fit said yes.\nYour fit was right.",
            "Technically you could live without it.\nBut should you? No.",
            "You've been looking for this.\nYou just didn't know what it was called yet.",
            "Logic said wait.\nVibes said add to cart.\nVibes win again.",
        ],
    },
}

CTAS = [
    "Link in bio. Limited run.",
    "Shop now — link in bio.",
    "Grab yours before it's gone.",
    "Cop it. Link in bio.",
    "Available now.",
    "Don't sleep on it. Link in bio.",
]

CORE = ["#hustle", "#smallbusiness", "#shopnow", "#entrepreneur",
        "#grind", "#barriobred", "#maxmoneysix"]

TYPE_TAGS = {
    "hoodie":    ["#hoodie", "#streetwear", "#hoodieseason", "#streetwearfashion", "#premiumhoodie", "#hoodielover"],
    "tee":       ["#graphictee", "#streetweartee", "#tshirt", "#tshirtdesign", "#streetwear", "#graphicdesign"],
    "accessory": ["#accessories", "#streetstyle", "#fashiondetails", "#accessoryoftheday", "#streetwear", "#style"],
    "other":     ["#shopsmall", "#streetstyle", "#handmade", "#limitededition", "#streetwear", "#shoplocal"],
}

VIBE_TAGS = {
    "street":    ["#streetstyled", "#streetculture", "#urbanfashion", "#streetwearculture"],
    "luxury":    ["#luxurystyle", "#premiumfashion", "#qualityfirst", "#luxurystreet"],
    "authentic": ["#chicanostyle", "#chicanopride", "#latinostreetwear", "#cultura"],
    "funny":     ["#outfitoftheday", "#ootd", "#relatable", "#fashionhumor"],
}

AUTHENTIC_MARKERS = ("barrio", "familia", "reina", "patrona", "cartel", "casa",
                     "blessed", "cultura", "chicano", "mexican", "pride", "latino")
LUXURY_MARKERS = ("gold", "24k", "luxury", "royal")
HOODIE_WORDS = ("hoodie", "sweatshirt", "pullover")
TEE_WORDS = ("tee", "t-shirt", "shirt")
ACCESSORY_WORDS = ("hat", "cap ", "sock", "beanie", "bag", "accessor")

_WORD_RE = re.compile(r"[a-z0-9]+")

# ── inference ─────────────────────────────────────────────────────────────

def infer_type(product: dict) -> str:
    category = str(product.get("category") or "").lower().strip()
    if category in ("hoodie", "tee", "accessory"):
        return category
    name = str(product.get("name") or "").lower()
    if any(w in name for w in HOODIE_WORDS):
        return "hoodie"
    if any(w in name for w in TEE_WORDS):
        return "tee"
    if any(w in name for w in ACCESSORY_WORDS):
        return "accessory"
    return "other"


def infer_vibe(product: dict) -> str:
    haystack = (str(product.get("name") or "") + " "
                + " ".join(str(p) for p in (product.get("points") or []))).lower()
    if any(m in haystack for m in AUTHENTIC_MARKERS):
        return "authentic"
    if any(m in haystack for m in LUXURY_MARKERS):
        return "luxury"
    return "street"

# ── assembly ──────────────────────────────────────────────────────────────

def _rot_pick(items: list[str], rot: int, offset: int = 0) -> str:
    return items[(rot + offset) % len(items)]


def build_hashtags(ptype: str, vibe: str) -> list[str]:
    tags = list(CORE)
    seen = set(tags)
    for tag in (TYPE_TAGS.get(ptype, TYPE_TAGS["other"])
                + VIBE_TAGS.get(vibe, VIBE_TAGS["street"])):
        if tag not in seen:
            seen.add(tag)
            tags.append(tag)
        if len(tags) >= 12:
            break
    return tags[:12]


def build_tags(ptype: str, vibe: str, product: dict, brand: str) -> list[str]:
    """Plain keywords for the YouTube API snippet.tags (<=500 chars total)."""
    seeds: list[str] = []
    for word in brand.lower().split():
        seeds.append(word)
    for word in _WORD_RE.findall(str(product.get("name") or "").lower()):
        if len(word) >= 4 and word not in ("with", "that", "this", "edition"):
            seeds.append(word)
    seeds += [t.lstrip("#") for t in CORE]
    seeds += [t.lstrip("#") for t in TYPE_TAGS.get(ptype, TYPE_TAGS["other"])]
    seeds += [t.lstrip("#") for t in VIBE_TAGS.get(vibe, VIBE_TAGS["street"])]
    seeds += ["shorts", "shorts video", "viral shorts", "streetwear brand"]
    tags: list[str] = []
    seen: set[str] = set()
    total = 0
    for seed in seeds:
        seed = seed.strip().lower()
        if not seed or seed in seen:
            continue
        cost = len(seed) + (1 if tags else 0)
        if total + cost > 500 or len(tags) >= 40:
            break
        seen.add(seed)
        tags.append(seed)
        total += cost
    return tags


def lookup_price(product_id: str) -> float | None:
    try:
        import campaign
        data = campaign.load_products(PRODUCTS_PATH)
    except Exception:
        return None
    for product in data.get("products") or []:
        if str(product.get("id")) == str(product_id):
            price = product.get("price")
            try:
                return float(price) if price is not None else None
            except (TypeError, ValueError):
                return None
    return None


def build_metadata(payload: dict, rot: int | None = None) -> dict:
    product = dict(payload.get("product") or {})
    brand = str(payload.get("brand") or "MAXMONEYSIX")
    ptype = infer_type(product)
    vibe = infer_vibe(product)
    if rot is None:
        try:
            rot = date.fromisoformat(str(payload.get("date"))).toordinal()
        except ValueError:
            rot = 0

    name = re.sub(r"[<>]", "", str(product.get("name") or brand)).replace("\n", " ").strip()
    link = str(product.get("link") or "").strip()
    hook = _rot_pick(HOOKS[ptype][vibe], rot, 0).replace("\n", " ").strip()
    body = _rot_pick(BODY[ptype][vibe], rot, 1)
    cta = _rot_pick(CTAS, rot, 2)

    # title: hook-led, <=100 chars with #shorts reserved
    suffix = " #shorts"
    budget = 100 - len(suffix)
    core = f"{hook} | {name}"
    if len(core) > budget:
        room = budget - len(name) - 3
        if room >= 12:
            hook = hook[: room - 1].rstrip(" ,.;:") + "…"
            core = f"{hook} | {name}"
        else:
            core = name
    title = (core + suffix)[:100]

    price = lookup_price(str(product.get("id") or ""))
    price_line = f"{name} — ${price:.2f}" if price is not None else name
    hashtags = build_hashtags(ptype, vibe)
    parts = [hook, body, price_line, cta]
    if link:
        parts.append(f"Paid link. {link}")
    parts.append(" ".join(hashtags))
    description = re.sub(r"[<>]", "", "\n\n".join(parts)).strip()
    if len(description.encode("utf-8")) > 5000:
        description = description.encode("utf-8")[:5000].decode("utf-8", "ignore").strip()

    return {
        "title": title,
        "tags": build_tags(ptype, vibe, product, brand),
        "hashtags": hashtags,
        "description": description,
        "type": ptype,
        "vibe": vibe,
        "hook": hook,
    }
