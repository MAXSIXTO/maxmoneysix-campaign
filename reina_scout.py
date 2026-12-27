"""Read-only YouTube research. Keep snapshots outside the daily upload queue."""
import json
from pathlib import Path
from datetime import datetime, timezone
import trends

def compare(rows, old, hours):
    prior = {item["video_id"]: item["views"] for item in old}
    for row in rows:
        baseline = prior.get(row["video_id"])
        row["recent_views_per_hour"] = (
            round((row["views"] - baseline)/hours, 2)
            if baseline is not None and hours > 0 and row["views"] >= baseline else None
        )
    return sorted(rows, key=lambda r: (
        r["recent_views_per_hour"] is not None and r["recent_views_per_hour"] > 0,
        r["recent_views_per_hour"] or 0, r["score"]), reverse=True)


import os
import threading
import time

ROOT = Path(os.getenv("MM6_SCOUT_DIR") or Path(__file__).parent / "trends" / "reina")
STATE = {"enabled": False, "mode": "research_only"}
LOCK = threading.Lock()


def latest(root=ROOT):
    path = max(root.glob("*.json"), default=None)
    return json.loads(path.read_text(encoding="utf8")) if path else {}


def run(root=ROOT, interval=3600):
    with LOCK:
        root.mkdir(parents=True, exist_ok=True)
        old = latest(root)
        now = time.time()
        elapsed = now - old.get("time", now)
        if old and elapsed < interval:
            return "cached"
        queries = {"apparel":"hoodie|sudadera|streetwear", "planner":"agenda digital|digital planner"}
        result = {"sources":{}, "candidates":[], "keyword":" | ".join(queries.values())}
        seen = set()
        for lane, terms in queries.items():
            previous = [row["video_id"] for row in old.get("candidates", [])
                        if row.get("lane","planner")==lane][:12]
            batch = trends.scan(50, terms, previous)
            result["captured_at"] = batch.get("captured_at", datetime.now(timezone.utc).isoformat())
            result["sources"][lane] = batch.get("sources",{}).get("youtube","unknown")
            rows = [row for row in batch["candidates"] if row["video_id"] not in seen]
            # Keep tracked IDs in the cohort and reserve space for new discoveries.
            rows.sort(key=lambda row: row["video_id"] not in previous)
            for row in rows[:25]:
                result["candidates"].append(dict(row, lane=lane))
                seen.add(row["video_id"])
        if not result["candidates"]:
            return "missing API key" if not trends.youtube_key() else "empty or failed search"
        result["time"] = now
        result["candidates"] = compare(result["candidates"],old.get("candidates",[]),elapsed/3600)
        path = root / datetime.fromtimestamp(now,timezone.utc).strftime("%Y%m%dT%H%M%SZ.json")
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(result,indent=2),encoding="utf8")
        temp.replace(path)
        return "saved"


def watch():
    STATE["enabled"] = True
    while True:
        try:
            status = run(interval=21600)
            wait = max(60, latest()["time"] + 21600 - time.time()) if status in ("saved","cached") else 21600
        except Exception as exc:
            status, wait = type(exc).__name__, 21600
        STATE.update(status=status,next_run_utc=datetime.fromtimestamp(time.time()+wait,timezone.utc).isoformat())
        time.sleep(wait)


if __name__ == "__main__":
    print(run())
