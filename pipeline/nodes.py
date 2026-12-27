"""Pipeline nodes. Every node returns a partial state dict and never raises:

lane failures are recorded in scout_log / analyze_error instead, so one dead
source cannot kill the run. Network calls only happen in scout and publish.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PATTERN_LIB = ROOT / "pattern-library"
QUERIES = [
    "hoodie streetwear short",
    "digital planner short",
    "clothing brand haul short",
]
PATTERN_QUESTION = (
    "What hook and retention patterns work best for streetwear "
    "and digital planner shorts?"
)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def wants(state: dict, stage: str) -> bool:
    stages = state.get("stages")
    if not stages:
        return True
    return stage in stages


# ---------------------------------------------------------------- extraction

def parse_views(text: str) -> int:
    m = re.search(r"([\d.,]+)\s*([KMB])?", (text or "").replace("\u00a0", " "))
    if not m:
        return 0
    try:
        num = float(m.group(1).replace(",", ""))
    except ValueError:
        return 0
    return int(num * {"K": 1e3, "M": 1e6, "B": 1e9}.get(m.group(2) or "", 1))


def extract_youtube_videos(data) -> list[dict]:
    """Walk a ytInitialData-like structure in document order, return research rows."""
    out: list[dict] = []
    seen: set[str] = set()

    def walk(node) -> None:
        if isinstance(node, dict):
            renderer = node.get("videoRenderer")
            if isinstance(renderer, dict):
                vid = renderer.get("videoId")
                if vid and vid not in seen:
                    seen.add(vid)
                    title_runs = (renderer.get("title") or {}).get("runs") or []
                    title = "".join(r.get("text", "") for r in title_runs) \
                        or (renderer.get("title") or {}).get("simpleText") or ""
                    view_text = (renderer.get("viewCountText") or {}).get("simpleText") or ""
                    owner_runs = (renderer.get("ownerText") or {}).get("runs") or []
                    author = owner_runs[0].get("text", "") if owner_runs else ""
                    title_l = title.lower()
                    out.append({
                        "platform": "youtube",
                        "source": "playwright",
                        "rights": "research only",
                        "video_id": vid,
                        "link": f"https://www.youtube.com/watch?v={vid}",
                        "title": title[:200],
                        "author": author,
                        "views": parse_views(view_text),
                        "view_text": view_text,
                        "duration_seconds": None,
                        "likes": 0, "comments": 0,
                        "velocity": 0,
                        "recent_views_per_hour": None,
                        "score": 0.0,
                        "is_template": any(w in title_l for w in ("capcut", "template")),
                        "matches_format": False,
                        "published_at": None,
                    })
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    return out


# ------------------------------------------------------------------ scout

def playwright_scout(queries: list[str], per_query: int = 8) -> tuple[list[dict], list[str]]:
    from playwright.sync_api import sync_playwright

    rows: list[dict] = []
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(locale="en-US", viewport={"width": 1280, "height": 900})
        page = context.new_page()
        for query in queries:
            try:
                page.goto(
                    f"https://www.youtube.com/results?search_query={quote(query)}",
                    wait_until="domcontentloaded", timeout=30000,
                )
                page.wait_for_timeout(2000)
                accept = page.locator('button:has-text("Accept all")')
                if accept.count():
                    try:
                        accept.first.click(timeout=3000)
                        page.wait_for_timeout(1500)
                    except Exception:
                        pass
                data = page.evaluate("() => window.ytInitialData || null")
                if not data:
                    errors.append(f"{query}: no ytInitialData")
                    continue
                found = extract_youtube_videos(data)
                for row in found[:per_query]:
                    row["source"] = f"playwright:{query}"
                    rows.append(row)
            except Exception as exc:
                errors.append(f"{query}: {type(exc).__name__}: {exc}")
        browser.close()
    return rows, errors


def scout(state: dict) -> dict:
    log: list[dict] = []
    if not wants(state, "scout"):
        return {}
    api_rows: list[dict] = []
    try:
        import reina_scout
        status = reina_scout.run()
        snapshot = reina_scout.latest()
        api_rows = snapshot.get("candidates", []) or []
        log.append({"lane": "youtube-api", "status": status, "count": len(api_rows)})
    except Exception as exc:
        log.append({"lane": "youtube-api", "error": f"{type(exc).__name__}: {exc}"})
    pw_rows: list[dict] = []
    try:
        pw_rows, pw_errors = playwright_scout(QUERIES)
        log.append({"lane": "playwright", "status": "ok" if pw_rows else "empty",
                    "count": len(pw_rows), "errors": pw_errors[:3]})
    except Exception as exc:
        log.append({"lane": "playwright", "error": f"{type(exc).__name__}: {exc}"})
    return {"candidates": api_rows + pw_rows, "scout_log": log}


# ----------------------------------------------------------------- verify

def rank_candidates(rows: list[dict], top_n: int = 10) -> list[dict]:
    """Dedupe by video_id, then rank per REINA.md: positive measured growth
    outranks lifetime scores; unmatched videos have no measured velocity."""
    best: dict[str, dict] = {}
    for row in rows:
        vid = row.get("video_id")
        if not vid:
            continue
        current = best.get(vid)
        if current is None:
            best[vid] = dict(row)
            continue
        merged = dict(current)
        for key, value in row.items():
            if value not in (None, "", 0, 0.0):
                merged[key] = value
        if merged.get("recent_views_per_hour") is None:
            merged["recent_views_per_hour"] = current.get("recent_views_per_hour")
        best[vid] = merged

    def sort_key(row: dict):
        rv = row.get("recent_views_per_hour")
        positive = 1 if (rv is not None and rv > 0) else 0
        return (positive, rv or 0, row.get("score") or 0, row.get("views") or 0)

    return sorted(best.values(), key=sort_key, reverse=True)[:top_n]


def verify(state: dict) -> dict:
    if not wants(state, "verify"):
        return {}
    return {"verified": rank_candidates(state.get("candidates") or [])}


# ---------------------------------------------------------------- analyze

def analyze(state: dict) -> dict:
    if not wants(state, "analyze"):
        return {}
    day = state.get("day") or date.today().isoformat()
    patterns = ""
    error: str | None = None
    graph = PATTERN_LIB / "graphify-out" / "graph.json"
    if not graph.exists():
        error = "pattern library graph missing (pattern-library/graphify-out/graph.json)"
    else:
        try:
            proc = subprocess.run(
                ["graphify", "query", PATTERN_QUESTION],
                cwd=PATTERN_LIB, capture_output=True, text=True,
                timeout=120, encoding="utf-8", errors="replace",
            )
            output = (proc.stdout or "").strip()
            if proc.returncode == 0 and output:
                patterns = output[:6000]
            else:
                error = ((proc.stderr or output) or "graphify query returned nothing")[:300]
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
    pending = PATTERN_LIB / "pending" / f"{day}.json"
    pending.parent.mkdir(parents=True, exist_ok=True)
    pending.write_text(json.dumps({
        "day": day,
        "candidates": state.get("verified") or [],
        "patterns_error": error,
        "queued_at": now_iso(),
    }, indent=2), encoding="utf-8")
    return {"patterns": patterns, "analyze_error": error, "pending_path": str(pending)}


# ---------------------------------------------------------------- produce

def produce(state: dict) -> dict:
    if not wants(state, "produce"):
        return {}
    import campaign
    day = date.fromisoformat(state.get("day") or date.today().isoformat())
    payload = campaign.build_day(day, None, None)
    top = (state.get("verified") or [None])[0]
    if top:
        payload["trend"] = {key: top.get(key) for key in (
            "platform", "source", "link", "title", "author", "score",
            "is_template", "matches_format",
        )}
    patterns = state.get("patterns") or ""
    if patterns:
        payload["reina_patterns"] = patterns[:4000]
        payload["reina_pending"] = state.get("pending_path")
    campaign.write_day(payload, campaign.OUT_DIR)
    md_path = campaign.OUT_DIR / f"{day.isoformat()}.md"
    if patterns and md_path.exists():
        markdown = md_path.read_text(encoding="utf-8")
        if "REINA pattern grounding" not in markdown:
            md_path.write_text(
                markdown + "\n\n## REINA pattern grounding\n\n" + patterns[:4000] + "\n",
                encoding="utf-8",
            )
    return {"queue": {
        "ok": True,
        "date": day.isoformat(),
        "product": payload["product"]["name"],
        "actor": payload["actor"]["name"],
        "trend": payload.get("trend"),
        "md": str(md_path),
        "patterns_attached": bool(patterns),
    }}


# ---------------------------------------------------------------- publish

def publish(state: dict) -> dict:
    if not wants(state, "publish"):
        return {}
    if not state.get("publish_requested"):
        return {"publish_result": {
            "skipped": True,
            "reason": "research mode (REINA.md) - pass --publish to upload",
        }}
    import youtube
    day = state.get("day") or date.today().isoformat()
    try:
        return {"publish_result": youtube.upload_day(day)}
    except Exception as exc:
        return {"publish_result": {
            "ok": False, "uploaded": False, "date": day,
            "error": f"{type(exc).__name__}: {exc}",
        }}
