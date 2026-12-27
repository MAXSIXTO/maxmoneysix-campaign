from __future__ import annotations

import argparse
import json
import math
import re
import os
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRENDS_DIR = HERE / "trends"
YT_URL = "https://www.googleapis.com/youtube/v3/videos"
UA = "Mozilla/5.0 (mmsx-campaign/1.0)"
TEMPLATE_WORDS = (
    "capcut", "template", "trend", "outfit", "fit check", "fitcheck",
    "streetwear", "shirt", "tee", "hoodie", "fashion", "style", "pov",
)
SKIP_WORDS = ("#ad", "giveaway", "promo", "shop now")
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


def scan_youtube(keyword: str, now: float, previous=()) -> tuple[list[dict], str]:
    key = youtube_key()
    if not key:
        return [], "skipped: YOUTUBE_API_KEY not set"
    try:
        query = urllib.parse.urlencode(dict(part="snippet", type="video", regionCode="US",
            videoDuration="short", publishedAfter=(datetime.fromtimestamp(now,timezone.utc)-timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            q=keyword or "streetwear hoodie|graphic tee", maxResults=25, key=key))
        hits = fetch_json("https://www.googleapis.com/youtube/v3/search?" + query)
        found = [hit["id"]["videoId"] for hit in hits.get("items", [])]
        ids = ",".join(dict.fromkeys(found + list(previous)[:25]))
        if not ids:
            return [], ""
        query = urllib.parse.urlencode(dict(part="snippet,statistics,contentDetails,status", id=ids, key=key))
        payload = fetch_json(YT_URL + "?" + query)
    except Exception as exc:
        return [], type(exc).__name__
    items = []
    for item in payload.get("items", []):
        duration = item.get("contentDetails",{}).get("duration","")
        match = re.fullmatch(r"PT(?:(\d+)M)?(?:(\d+)S)?",duration)
        if not match or item.get("status",{}).get("privacyStatus") != "public":
            continue
        seconds = 60*int(match[1] or 0)+int(match[2] or 0)
        if 0 < seconds <= 180 and "viewCount" in item.get("statistics",{}):
            item["seconds"] = seconds
            items.append(item)
    return youtube_rows(items, keyword, now), ""


def youtube_rows(items: list[dict], keyword: str, now: float) -> list[dict]:
    rows: list[dict] = []
    for item in items:
        snippet = item.get("snippet") or {}
        stats = item.get("statistics") or {}
        title = (snippet.get("title") or "").strip()
        if re.search(r"\b(gaming|minecraft|roblox|fortnite|brawl stars|official trailer|official music video|gameplay)\b", title, re.I):
            continue
        if keyword and not any(term.strip() in title.lower() for term in keyword.lower().split("|")):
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
            "source": "streetwear search", "rights": "research only",
            "video_id": item.get("id", ""),
            "link": f"https://www.youtube.com/watch?v={item.get('id', '')}",
            "title": title[:200], "duration_seconds": item.get("seconds"),
            "published_at": snippet.get("publishedAt"), "short_verified": False,
            "channel_id": snippet.get("channelId"),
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
        row["score"] = round(min(100.0, 100 * (0.60 * vr + 0.40 * er + boost)), 1)
    rows.sort(key=lambda r: r["score"], reverse=True)
    return rows


def scan(limit: int = 20, keyword: str = "", previous=()) -> dict:
    now = datetime.now(timezone.utc).timestamp()
    captured = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sources: dict[str, str] = {}
    rows: list[dict] = []

    yt_rows, yt_err = scan_youtube(keyword, now, previous)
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
