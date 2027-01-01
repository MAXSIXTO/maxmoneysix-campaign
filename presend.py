#!/usr/bin/env python3
"""Pre-send gate for MAXMONEYSIX campaign content.

Every post must pass check() before it leaves the system: an X post, a
Pinterest pin, a short-video script or caption. The daily job runs the gate on
the whole pack, and the CLI runs it on one day's pack file. A sender must call
gate() or gate_pack() and stop when it raises PreSendError.

Optional human approval: --approve records the SHA-256 of the exact pack file
in state/presend/<date>.json. --require-approval fails unless that record
matches the file's current digest, so an edited pack needs a fresh approval.

CLI:
  python3 presend.py --date 2027-01-01
  python3 presend.py --date 2027-01-01 --approve
  python3 presend.py --date 2027-01-01 --require-approval
  python3 presend.py --file queue/2027-01-01.pack.json --require-approval
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
QUEUE_DIR = HERE / "queue"
APPROVAL_DIR = HERE / "state" / "presend"
ALLOWED_HOSTS = ("lareina.homes", "www.lareina.homes")
SIGNOFF = "You did not see this from me. The picks are on my page."
URL_RE = re.compile(r"https?://\S+")
BANNED_HOST_RE = re.compile(r"(?:amazon\.|amzn\.to|a\.co/|the-gear-verdict|tag=)", re.I)
BANNED_CLAIM_RE = re.compile(
    r"\b(guaranteed|guarantee|bestseller|best seller|amazon'?s choice|cure|miracle|"
    r"risk[- ]free|get rich|100%)\b",
    re.I,
)
FORBIDDEN_RE = re.compile(r"forbid|prohibid", re.I)


class PreSendError(Exception):
    def __init__(self, message: str, errors: list[str] | None = None):
        super().__init__(message)
        self.errors = errors or []


def check(item: dict) -> dict:
    """Check one pack item. Returns {ok, errors, part, slot}."""
    errors: list[str] = []
    if not isinstance(item, dict):
        return {"ok": False, "errors": ["item must be an object"], "part": None, "slot": None}
    part = item.get("part")
    slot = item.get("slot")
    product = item.get("product") or {}
    link = str(product.get("link") or "")
    host = (urlparse(link).hostname or "").lower()
    if not link.startswith("https://") or host not in ALLOWED_HOSTS:
        errors.append("link must go to lareina.homes")
    blob = json.dumps(item, ensure_ascii=True)
    if BANNED_HOST_RE.search(blob):
        errors.append("contains an Amazon, Gear Verdict or tag link")
    if "$" in blob:
        errors.append("contains a price")
    claim = BANNED_CLAIM_RE.search(blob)
    if claim:
        errors.append(f"contains a banned claim: {claim.group(0)}")
    if not isinstance(part, int) or part < 1:
        errors.append("series part must be a positive integer")

    x = str(item.get("x_post") or "")
    if not x:
        errors.append("X post is empty")
    if len(x) >= 280:
        errors.append(f"X post is {len(x)} characters (must be under 280)")
    if "#ad" not in x.lower():
        errors.append("X post needs #ad")
    if x.count(link) != 1:
        errors.append("X post must contain the product link once")
    if not FORBIDDEN_RE.search(x):
        errors.append("X post must carry the forbidden line")

    pin = item.get("pinterest") or {}
    if len(str(pin.get("title") or "")) >= 100:
        errors.append("Pinterest title must be under 100 characters")
    if len(str(pin.get("description") or "")) > 500:
        errors.append("Pinterest description must be at most 500 characters")
    if pin.get("link") != link:
        errors.append("Pinterest link must match the product link")
    if not FORBIDDEN_RE.search(str(pin.get("title") or "") + " " + str(pin.get("description") or "")):
        errors.append("Pinterest pin must carry the forbidden line")

    video = item.get("video") or {}
    seconds = video.get("seconds")
    if not isinstance(seconds, int) or not (18 <= seconds <= 30):
        errors.append(f"video script is {seconds} seconds (must be 18-30)")
    shots = video.get("shots") or []
    if not (3 <= len(shots) <= 6):
        errors.append("video shot list must have 3 to 6 shots")
    script = str(video.get("script") or "")
    caption = str(video.get("caption") or "")
    if URL_RE.search(script):
        errors.append("video spoken lines must not contain links")
    if not FORBIDDEN_RE.search(script[:60]):
        errors.append("video must open with the forbidden line")
    if SIGNOFF not in script:
        errors.append("video script must carry the exact sign-off")
    if SIGNOFF not in caption:
        errors.append("caption must carry the exact sign-off")
    if "paid link" not in caption.lower():
        errors.append("video caption needs 'Paid link'")
    if caption.count(link) != 1:
        errors.append("video caption must contain the product link once")
    if not FORBIDDEN_RE.search(caption):
        errors.append("video caption must carry the forbidden line")
    return {"ok": not errors, "errors": errors, "part": part, "slot": slot}


def digest(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def approval_path(day: str, approval_dir: Path | None = None) -> Path:
    base = Path(approval_dir) if approval_dir is not None else APPROVAL_DIR
    return base / f"{day}.json"


def approve(day: str, payload: dict, approval_dir: Path | None = None, by: str = "") -> Path:
    path = approval_path(day, approval_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "date": day,
        "digest": digest(payload),
        "approved_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "approved_by": by or "owner",
        "slots": payload.get("slots"),
    }
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return path


def is_approved(day: str, payload: dict, approval_dir: Path | None = None) -> bool:
    try:
        record = json.loads(approval_path(day, approval_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return record.get("date") == day and record.get("digest") == digest(payload)


def check_pack(payload: dict, require_approval: bool = False, require_unique: bool = True) -> dict:
    """Check every item in a pack plus the approval record."""
    items = payload.get("items") or []
    failures: list[dict] = []
    for index, item in enumerate(items):
        result = check(item)
        if not result["ok"]:
            failures.append({"slot": result.get("slot", index + 1), "errors": result["errors"]})
    if require_unique:
        seen_x: set[str] = set()
        seen_scripts: set[str] = set()
        for index, item in enumerate(items):
            x = str(item.get("x_post") or "")
            script = str((item.get("video") or {}).get("script") or "")
            if x and x in seen_x:
                failures.append({"slot": item.get("slot", index + 1), "errors": ["duplicate X post in this pack"]})
            if script and script in seen_scripts:
                failures.append({"slot": item.get("slot", index + 1), "errors": ["duplicate video script in this pack"]})
            seen_x.add(x)
            seen_scripts.add(script)
    parts = [item.get("part") for item in items]
    if parts and parts != list(range(parts[0], parts[0] + len(parts))):
        failures.append({"slot": None, "errors": ["series part numbers must be continuous"]})
    day = str(payload.get("date") or "")
    approved = bool(day) and is_approved(day, payload)
    if require_approval and not approved:
        failures.append({"slot": None, "errors": ["human approval missing or the pack changed after approval"]})
    return {
        "ok": not failures,
        "date": day,
        "checked": len(items),
        "failed": len(failures),
        "failures": failures[:20],
        "approval": {"required": require_approval, "approved": approved, "digest": digest(payload)},
    }


def gate(item: dict) -> dict:
    """Call before sending one item. Raises PreSendError when blocked."""
    result = check(item)
    if not result["ok"]:
        raise PreSendError("Pre-send blocked slot %s" % result.get("slot"), result["errors"])
    return result


def gate_pack(payload: dict, require_approval: bool = False) -> dict:
    """Call before sending a whole pack. Raises PreSendError when blocked."""
    result = check_pack(payload, require_approval=require_approval)
    if not result["ok"]:
        detail = "; ".join(e for f in result["failures"] for e in f["errors"])
        raise PreSendError("Pre-send blocked pack %s: %s" % (result.get("date"), detail), [detail])
    return result


def load_pack(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def default_pack_path(day: str, queue_dir: Path | None = None) -> Path:
    base = Path(queue_dir) if queue_dir is not None else QUEUE_DIR
    return base / f"{day}.pack.json"


def main(argv: list[str] | None = None) -> int:
    global APPROVAL_DIR
    parser = argparse.ArgumentParser(description="Pre-send gate for a MAXMONEYSIX pack.")
    parser.add_argument("--date", help="YYYY-MM-DD; reads queue/<date>.pack.json")
    parser.add_argument("--file", type=Path, help="path to a pack JSON file")
    parser.add_argument("--queue-dir", type=Path, default=None)
    parser.add_argument("--approval-dir", type=Path, default=None)
    parser.add_argument("--approve", action="store_true", help="record human approval of this exact pack")
    parser.add_argument("--require-approval", action="store_true")
    args = parser.parse_args(argv)
    if not args.date and not args.file:
        parser.error("pass --date or --file")
    if args.approval_dir is not None:
        APPROVAL_DIR = args.approval_dir
    if args.date:
        try:
            date.fromisoformat(args.date)
        except ValueError:
            parser.error("--date must be YYYY-MM-DD")
        path = default_pack_path(args.date, args.queue_dir)
    else:
        path = args.file
    if not path.is_file():
        print(json.dumps({"ok": False, "error": f"pack file not found: {path}"}, indent=2))
        return 1
    payload = load_pack(path)
    day = args.date or str(payload.get("date") or "")
    if args.approve:
        saved = approve(day, payload)
        print(json.dumps({"ok": True, "approved": day, "file": str(saved), "digest": digest(payload)}, indent=2))
        return 0
    result = check_pack(payload, require_approval=args.require_approval)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
