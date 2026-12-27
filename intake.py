"""Private local review of an authorized original master. No network or queue writes."""
import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def review(record):
    key = record["video_id"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", key):
        raise ValueError("Expected YouTube ID")
    first, second = record["observations"]
    for sample in (first, second):
        if type(sample["views"]) is not int or sample["views"] < 0:
            raise ValueError("Invalid count")
        if type(sample["unix_time"]) is not int or sample["unix_time"] <= 0:
            raise ValueError("Invalid observation time")
    gap = second["unix_time"] - first["unix_time"]
    gain = second["views"] - first["views"]
    if gap < 3600 or gain <= 0:
        raise ValueError("Positive growth over at least one hour required")
    if record["rights"] not in ("owned","licensed") or record["commercial_edit_clearance"] is not True:
        raise ValueError("Commercial edit rights required")
    master, evidence = (Path(record[k]).resolve(strict=True) for k in ("master","evidence"))
    if master == evidence or not evidence.is_file() or not evidence.stat().st_size or not master.is_file():
        raise ValueError("Provide separate rights evidence and original master")
    output = subprocess.check_output(["ffprobe","-v","error","-protocol_whitelist","file",
        "-f","mov","-select_streams","v:0","-show_entries","stream=width,height,duration",
        "-of","json",str(master)],timeout=30)
    stream = json.loads(output)["streams"][0]
    seconds = float(stream["duration"])
    if not math.isfinite(seconds) or not 0 < seconds <= 180 or not stream["height"] >= stream["width"] > 0:
        raise ValueError("Expected a vertical or square Short up to 180 seconds")
    return dict(status="HUMAN_REVIEW_ONLY", video_id=key, views_per_hour=round(gain*3600/gap,2),
                master_sha256=digest(master), evidence_sha256=digest(evidence), seconds=seconds)


if __name__ == "__main__":
    print(json.dumps(review(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))),indent=2))
