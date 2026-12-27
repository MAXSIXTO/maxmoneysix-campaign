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

if __name__ == "__main__":
    root = Path(__file__).parent / "trends" / "reina"
    root.mkdir(parents=True, exist_ok=True)
    last = max(root.glob("*.json"), default=None)
    old = json.loads(last.read_text(encoding="utf8")) if last else {}
    now = datetime.now(timezone.utc)
    hours = (now.timestamp()-old.get("time",now.timestamp()))/3600
    if old and hours < 1:
        raise SystemExit("Use the last snapshot or wait one hour to measure growth.")
    result = trends.scan(25, "sudadera|hoodie|agenda digital")
    if not result["candidates"]:
        raise SystemExit(result["sources"]["youtube"] + " / No matching videos")
    result["time"] = now.timestamp()
    result["candidates"] = compare(result["candidates"],old.get("candidates",[]),hours)
    path = root / now.strftime("%Y%m%dT%H%M%SZ.json")
    path.write_text(json.dumps(result,indent=2),encoding="utf8")
    print(path)
