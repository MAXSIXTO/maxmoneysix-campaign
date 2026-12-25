#!/usr/bin/env python3
"""Find the best-performing viral videos for MAXMONEYSIX.

Data sources, tried in this order (all optional, failures never stop the run):
  1. Vendored TikTok scraper (omkarcloud/tiktok-scraper, MIT) - For You feed
     and Explore tabs (Outfit, Beauty Care). Best data: plays, likes, shares,
     saves, follower count, publish time.
  2. Browserless cloud browser (needs BROWSERLESS_TOKEN) - loads TikTok Explore
     and reads the page's own /api/explore/item_list responses.
  3. tikwm public feed (no key) - fallback when the first two are blocked.
  4. YouTube mostPopular chart (needs YOUTUBE_API_KEY, free).

Virality score (percentile of):
  velocity     = views / max(hours since publish, 6)
  engagement   = (likes + 4*comments + 8*shares + 2*saves) / views
  viral_coeff  = views / max(followers, 1)   (small account, big reach)

Run:  python3 trends.py            # today's scan
      python3 trends.py --limit 20 --keyword capcut
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRENDS_DIR = HERE / "trends"
VENDOR_DIR = HERE / "vendor" / "tiktok_scraper"
FEED_URL = "https://www.tikwm.com/api/feed/list"
YT_URL = "https://www.googleapis.com/youtube/v3/videos"
BROWSERLESS_URL = "https://production-sfo.browserless.io/function"
UA = "Mozilla/5.0 (mmsx-campaign/1.0)"
TEMPLATE_WORDS = (
    "capcut", "template", "trend", "outfit", "fit check", "fitcheck",
    "streetwear", "shirt", "tee", "hoodie", "fashion", "style", "pov",
)
SKIP_WORDS = ("#ad", "giveaway", "promo", "shop now")
EXPLORE_TABS = ("outfit", "beauty-care")

BROWSERLESS_JS = r"""
export default async function ({ page, context }) {
  const items = [];
  page.on('response', async (resp) => {
    if (resp.url().includes('/api/explore/item_list') || resp.url().includes('/api/recommend/item_list')) {
      try {
        const j = await resp.json();
        for (const it of (j.itemList || [])) {
          items.push({
            id: it.id, desc: it.desc || '',
            author: it.author && it.author.uniqueId,
            stats: it.stats || {}, authorStats: it.authorStats || {},
            createTime: it.createTime || 0
          });
        }
      } catch (e) {}
    }
  });
  await page.goto(context.url, { waitUntil: 'domcontentloaded', timeout: 30000 });
  await new Promise(r => setTimeout(r, 8000));
  return { data: { count: items.length, items: items.slice(0, 40) }, type: 'application/json' };
}
"""


def browserless_token() -> str:
    return (os.environ.get("BROWSERLESS_TOKEN") or os.environ.get("BROWSERLESS") or "").strip()


def youtube_key() -> str:
    return (os.environ.get("YOUTUBE_API_KEY") or os.environ.get("YOUTUBE") or "").strip()


def looks_like_format(title: str) -> bool:
    low = title.lower()
    if any(word in low for word in SKIP_WORDS):
        return False
    return any(word in low for word in TEMPLATE_WORDS)


def age_hours(published: float, now: float) -> float:
    return max((now - published) / 3600.0, 0.0)


def raw_metrics(views: int, likes: int, comments: int, shares: int, saves: int, followers: int, age_h: float) -> dict:
    velocity = views / max(age_h, 6.0)
    engagement = (likes + 4 * comments + 8 * shares + 2 * saves) / max(views, 1)
    viral_coeff = views / max(followers, 1)
    return {
        "age_hours": round(age_h, 1),
        "velocity": round(velocity, 1),
        "engagement": round(engagement, 4),
        "viral_coeff": round(viral_coeff, 2),
    }


def percentile(values: list[float]) -> list[float]:
    """Percentile rank 0..1 for each value; ties share the top rank."""
    if not values:
        return []
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(values):
        j = i
        while j + 1 < len(values) and values[order[j + 1]] == values[order[i]]:
            j += 1
        rank = (j + 1) / len(values)
        for k in range(i, j + 1):
            ranks[order[k]] = rank
        i = j + 1
    return ranks


def fetch_json(url: str, timeout: int = 15) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def tiktok_row(video_id: str, link: str, title: str, author: str, views: int, likes: int,
               comments: int, shares: int, saves: int, followers: int, published: float,
               now: float, source: str) -> dict:
    m = raw_metrics(views, likes, comments, shares, saves, followers, age_hours(published, now))
    return {
        "platform": "tiktok",
        "source": source,
        "video_id": video_id,
        "link": link,
        "title": title[:200],
        "author": author,
        "views": views,
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "followers": followers,
        **m,
        "is_template": any(w in title.lower() for w in ("capcut", "template")),
        "matches_format": looks_like_format(title),
    }


def scan_vendored(keyword: str, now: float) -> tuple[list[dict], str]:
    """TikTok For You feed + Outfit/Beauty Care explore tabs via the vendored scraper."""
    if not (VENDOR_DIR / "tiktok").is_dir():
        return [], "vendored scraper missing"
    if str(VENDOR_DIR) not in sys.path:
        sys.path.insert(0, str(VENDOR_DIR))
    try:
        from tiktok import discovery
    except Exception as exc:
        return [], f"scraper deps missing ({type(exc).__name__})"
    batches = [("trending", lambda: discovery.get_trending("us"))]
    for tab in EXPLORE_TABS:
        batches.append((f"explore:{tab}", lambda t=tab: discovery.get_explore(t, "us")))
    rows: list[dict] = []
    errors: list[str] = []
    for label, call in batches:
        try:
            payload = call()
        except Exception as exc:
            errors.append(f"{label}: {type(exc).__name__}: {exc}")
            continue
        for v in payload.get("videos") or []:
            if v.get("is_ad") or v.get("type") != "video":
                continue
            title = (v.get("description") or "").strip()
            if keyword and keyword.lower() not in title.lower():
                continue
            stats = v.get("stats") or {}
            author = v.get("author") or {}
            astats = v.get("author_stats") or {}
            published = 0.0
            try:
                published = datetime.fromisoformat(str(v.get("created_at") or "").replace("Z", "+00:00")).timestamp()
            except ValueError:
                published = now
            rows.append(tiktok_row(
                str(v.get("id") or ""),
                str(v.get("link") or ""),
                title,
                str(author.get("username") or ""),
                int(stats.get("play_count") or 0),
                int(stats.get("like_count") or 0),
                int(stats.get("comment_count") or 0),
                int(stats.get("share_count") or 0),
                int(stats.get("save_count") or 0),
                int(astats.get("follower_count") or 0),
                published, now, label,
            ))
    return rows, "; ".join(errors)


def scan_browserless(keyword: str, now: float) -> tuple[list[dict], str]:
    token = browserless_token()
    if not token:
        return [], "skipped: BROWSERLESS_TOKEN not set"
    body = json.dumps({"code": BROWSERLESS_JS, "context": {"url": "https://www.tiktok.com/explore"}}).encode("utf-8")
    req = urllib.request.Request(
        f"{BROWSERLESS_URL}?token={urllib.parse.quote(token)}",
        data=body, headers={"Content-Type": "application/json", "User-Agent": UA}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as exc:
        return [], f"{type(exc).__name__}: {exc}"
    data = payload.get("data") or payload
    rows: list[dict] = []
    for it in data.get("items") or []:
        title = (it.get("desc") or "").strip()
        if keyword and keyword.lower() not in title.lower():
            continue
        stats = it.get("stats") or {}
        astats = it.get("authorStats") or {}
        author = str(it.get("author") or "")
        vid = str(it.get("id") or "")
        rows.append(tiktok_row(
            vid, f"https://www.tiktok.com/@{author}/video/{vid}", title, author,
            int(stats.get("playCount") or 0), int(stats.get("diggCount") or 0),
            int(stats.get("commentCount") or 0), int(stats.get("shareCount") or 0),
            int(stats.get("collectCount") or 0), int(astats.get("followerCount") or 0),
            float(it.get("createTime") or 0) or now, now, "browserless",
        ))
    return rows, ""


def scan_tikwm(keyword: str, now: float) -> tuple[list[dict], str]:
    query = urllib.parse.urlencode({"count": "30", "region": "US"})
    try:
        payload = fetch_json(f"{FEED_URL}?{query}")
        if payload.get("code") != 0:
            raise ValueError(f"feed error: {payload.get('msg', 'unknown')}")
    except Exception as exc:
        return [], f"{type(exc).__name__}: {exc}"
    rows: list[dict] = []
    for item in payload.get("data") or []:
        title = (item.get("title") or "").strip()
        if keyword and keyword.lower() not in title.lower():
            continue
        author = (item.get("author") or {}).get("unique_id", "")
        vid = str(item.get("video_id") or "")
        rows.append(tiktok_row(
            vid, f"https://www.tiktok.com/@{author}/video/{vid}", title, author,
            int(item.get("play_count") or 0), int(item.get("digg_count") or 0),
            int(item.get("comment_count") or 0), int(item.get("share_count") or 0),
            0, 0, float(item.get("create_time") or 0) or now, now, "tikwm",
        ))
    return rows, ""


def scan_youtube(keyword: str, now: float) -> tuple[list[dict], str]:
    key = youtube_key()
    if not key:
        return [], "skipped: YOUTUBE_API_KEY not set"
    query = urllib.parse.urlencode({
        "part": "snippet,statistics", "chart": "mostPopular",
        "regionCode": "US", "maxResults": "50", "key": key,
    })
    try:
        payload = fetch_json(f"{YT_URL}?{query}", timeout=20)
    except Exception as exc:
        return [], f"{type(exc).__name__}: {exc}"
    return youtube_rows(payload.get("items") or [], keyword, now), ""


def youtube_rows(items: list[dict], keyword: str, now: float) -> list[dict]:
    rows: list[dict] = []
    for item in items:
        snippet = item.get("snippet") or {}
        stats = item.get("statistics") or {}
        title = (snippet.get("title") or "").strip()
        if keyword and keyword.lower() not in title.lower():
            continue
        try:
            published = datetime.fromisoformat(str(snippet.get("publishedAt") or "").replace("Z", "+00:00")).timestamp()
        except ValueError:
            published = now
        views = int(stats.get("viewCount") or 0)
        likes = int(stats.get("likeCount") or 0)
        comments = int(stats.get("commentCount") or 0)
        m = raw_metrics(views, likes, comments, 0, 0, 0, age_hours(published, now))
        rows.append({
            "platform": "youtube",
            "source": "mostPopular",
            "video_id": item.get("id", ""),
            "link": f"https://www.youtube.com/shorts/{item.get('id', '')}",
            "title": title[:200],
            "author": snippet.get("channelTitle", ""),
            "views": views, "likes": likes, "comments": comments, "shares": 0,
            "followers": 0, **m,
            "is_template": any(w in title.lower() for w in ("capcut", "template")),
            "matches_format": looks_like_format(title),
        })
    return rows


def rank(rows: list[dict]) -> list[dict]:
    vel = percentile([math.log1p(r["velocity"]) for r in rows])
    eng = percentile([r["engagement"] for r in rows])
    coeff = percentile([math.log1p(r["viral_coeff"]) for r in rows])
    for row, vr, er, cr in zip(rows, vel, eng, coeff):
        boost = 0.0
        if row.get("is_template"):
            boost += 0.15
        if row.get("matches_format"):
            boost += 0.08
        if str(row.get("source", "")).startswith("explore:outfit"):
            boost += 0.08
        row["score"] = round(min(100.0, 100 * (0.45 * vr + 0.25 * er + 0.20 * cr + boost)), 1)
    rows.sort(key=lambda r: r["score"], reverse=True)
    return rows


def scan(limit: int = 20, keyword: str = "") -> dict:
    now = datetime.now(timezone.utc).timestamp()
    captured = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sources: dict[str, str] = {}
    rows: list[dict] = []

    vendors, vendors_err = scan_vendored(keyword, now)
    sources["tiktok"] = vendors_err or "ok"
    rows += vendors
    # Browserless adds a second TikTok feed when a token is set. When the
    # vendored scraper gives no rows, Browserless is the fallback.
    if vendors and not browserless_token():
        sources["browserless"] = "skipped: BROWSERLESS_TOKEN not set"
    else:
        bl_rows, bl_err = scan_browserless(keyword, now)
        sources["browserless"] = bl_err or "ok"
        rows += bl_rows
    if not rows:
        fallback, fb_err = scan_tikwm(keyword, now)
        sources["tikwm"] = fb_err or "ok"
        rows += fallback
    else:
        sources["tikwm"] = "skipped: tiktok source ok"

    yt_rows, yt_err = scan_youtube(keyword, now)
    sources["youtube"] = yt_err or "ok"
    rows += yt_rows

    unique: dict[str, dict] = {}
    for row in rows:
        unique.setdefault(row["link"], row)
    return {
        "captured_at": captured,
        "sources": sources,
        "keyword": keyword,
        "candidates": rank(list(unique.values()))[:limit],
    }


def write_scan(payload: dict, day: date, out_dir: Path = TRENDS_DIR) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{day.isoformat()}.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan for the best-performing viral videos.")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--keyword", default="")
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    args = parser.parse_args(argv)
    payload = scan(args.limit, args.keyword)
    path = write_scan(payload, args.date)
    print(f"Wrote {path}")
    print(f"Sources: {payload['sources']}")
    for row in payload["candidates"]:
        print(f"{row['score']:>5}  {row['platform']:<7}  {row['source']:<16} {row['views']:>10}  {row['link']}  {row['title'][:50]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
