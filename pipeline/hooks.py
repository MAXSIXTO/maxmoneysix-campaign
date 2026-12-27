"""Hook factory: five hook variants per video, one per psychology framework.

All six standing-order frameworks must appear across each batch:
Zaltman (visual metaphor), Cialdini (social proof/scarcity), Zeigarnik
(open loop), Machiavelli (envy/power), Schwartz (identity awareness),
Harvard (foot-in-the-door / loss aversion). Pure functions - no network.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "trends" / "hooks.jsonl"

FRAMEWORKS = ["Zaltman", "Cialdini", "Zeigarnik", "Machiavelli", "Schwartz", "Harvard"]

# Pattern-library tokens that strengthen a hook's score when present in graphify output.
PATTERN_TOKENS = {
    "open_loop": ["curiosity", "loop", "hook", "open"],
    "loss_frame": ["scarcity", "delayed-payoff", "payoff", "delay"],
    "identity": ["caption", "context", "niche"],
    "social_proof": ["co-branded", "cta", "franchise"],
    "envy": ["anticipation", "god node", "b-roll", "cutaway"],
}


def _variants(product: str, actor: str, trend_title: str, trend_views: int) -> list[dict]:
    trend = (trend_title or "the trend everyone's copying").strip()
    views = f"{trend_views:,}" if trend_views else "10,000+"
    return [
        {"hook_id": "open_loop", "frameworks": ["Zeigarnik"],
         "text": f"Nobody thought {product} would hit like this - wait for the last shot."},
        {"hook_id": "loss_frame", "frameworks": ["Harvard", "Cialdini"],
         "text": f"You'll see {product} everywhere after it's gone. Watch before the rest catch on."},
        {"hook_id": "identity", "frameworks": ["Schwartz", "Harvard"],
         "text": f"If your fits feel generic, start here. Yes, {product} is the one."},
        {"hook_id": "social_proof", "frameworks": ["Cialdini"],
         "text": f"{views} people already stopped for {trend}. See what the hype is about."},
        {"hook_id": "envy", "frameworks": ["Machiavelli", "Zaltman"],
         "text": f"{actor} walked in wearing {product} and the whole room went quiet."},
    ]


def score_hook(hook: dict, patterns: str) -> float:
    text = (patterns or "").lower()
    tokens = PATTERN_TOKENS.get(hook["hook_id"], [])
    hits = sum(1 for token in tokens if token in text)
    coverage = 1.0 if len(hook.get("frameworks") or []) > 1 else 0.5
    return round(2.0 * hits + coverage, 2)


def build_hooks(product: str, actor: str, trend_title: str = "", trend_views: int = 0,
                patterns: str = "") -> list[dict]:
    """Five scored, ranked hooks covering all six frameworks."""
    hooks = []
    for hook in _variants(product, actor, trend_title, trend_views):
        entry = dict(hook)
        entry["score"] = score_hook(entry, patterns)
        hooks.append(entry)
    return sorted(hooks, key=lambda h: h["score"], reverse=True)


def append_ledger(day: str, hooks: list[dict], video_id: str | None = None,
                  path: Path | None = None) -> Path:
    ledger = path or LEDGER
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8") as handle:
        for hook in hooks:
            handle.write(json.dumps({
                "day": day, "hook_id": hook["hook_id"], "frameworks": hook["frameworks"],
                "text": hook["text"], "score": hook["score"], "video_id": video_id,
                "measured": None,
            }, ensure_ascii=False) + "\n")
    return ledger


def read_ledger(path: Path | None = None) -> list[dict]:
    ledger = path or LEDGER
    if not ledger.exists():
        return []
    rows = []
    for line in ledger.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


def attach_measurement(day: str, video_id: str, performance: dict, path: Path | None = None) -> int:
    """Stamp measured stats onto ledger rows for a day. Returns rows updated."""
    ledger = path or LEDGER
    rows = read_ledger(ledger)
    updated = 0
    for row in rows:
        if row.get("day") == day and not row.get("measured"):
            row["video_id"] = video_id
            row["measured"] = performance
            updated += 1
    if updated:
        ledger.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
            encoding="utf-8",
        )
    return updated
