#!/usr/bin/env python3
"""Daily job and 24/7 scheduler for the MAXMONEYSIX campaign.

Standard library only. One daily job does two things:
  1. Scan for the top viral videos (trends.scan) and write trends/YYYY-MM-DD.json.
  2. Build the day's queue (campaign.build_day) and the day's high-volume pack
     (pack.build_pack). Writes queue/YYYY-MM-DD.* and queue/YYYY-MM-DD.pack.*.

The daily job also runs the pre-send gate (presend.check_pack) on the pack and
reports ready_to_send. No item may be sent until that gate passes.

The scheduler thread runs the job once a day at RUN_HOUR_UTC:RUN_MINUTE_UTC
(default 06:00 UTC). If today has no queue yet when the server starts, the job
runs on start (SCHEDULER_ON_START=0 turns this off).

Env vars:
  ENABLE_SCHEDULER     1 (default) or 0
  RUN_HOUR_UTC         0-23, default 6
  RUN_MINUTE_UTC       0-59, default 0
  SCHEDULER_ON_START   1 (default) or 0
  MM6_PACK_SLOTS       slots per day in the pack, default 12, max 120
"""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import campaign
import pack
import presend
import trends
import youtube

HERE = Path(__file__).resolve().parent
STATE_DIR = HERE / "state"
LAST_FILE = STATE_DIR / "last_daily.json"
ID_RE = re.compile(r"^[a-z0-9-]+$")

JOB_LOCK = threading.Lock()
STATE_LOCK = threading.Lock()
LAST_RESULT: dict | None = None
SCHEDULER: dict = {
    "enabled": False,
    "run_hour_utc": 6,
    "run_minute_utc": 0,
    "next_run_utc": None,
    "last_check_utc": None,
}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_time() -> tuple[int, int]:
    hour = int(os.environ.get("RUN_HOUR_UTC", "6"))
    minute = int(os.environ.get("RUN_MINUTE_UTC", "0"))
    return min(max(hour, 0), 23), min(max(minute, 0), 59)


def next_run(now: datetime | None = None, hour: int | None = None, minute: int | None = None) -> datetime:
    """Next UTC run time at hour:minute. If that time passed today, use tomorrow."""
    now = now or datetime.now(timezone.utc)
    if hour is None or minute is None:
        h, m = run_time()
        hour = h if hour is None else hour
        minute = m if minute is None else minute
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target


def save_last(result: dict) -> None:
    global LAST_RESULT
    with STATE_LOCK:
        LAST_RESULT = result
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        LAST_FILE.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError:
        pass


def load_last() -> dict | None:
    with STATE_LOCK:
        if LAST_RESULT is not None:
            return dict(LAST_RESULT)
    try:
        return json.loads(LAST_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def scheduler_state() -> dict:
    hour, minute = run_time()
    with STATE_LOCK:
        state = dict(SCHEDULER)
    state["run_hour_utc"] = hour
    state["run_minute_utc"] = minute
    return state


def run_daily(day: date | None = None, product: str | None = None, actor: str | None = None,
              scan: bool = True) -> dict:
    """Run the daily job once. Returns a result dict with ok true or false.

    A second call while a job runs returns ok false with a busy error.
    A failed job never deletes the last good queue or trend file.
    """
    if not JOB_LOCK.acquire(blocking=False):
        return {"ok": False, "date": (day or date.today()).isoformat(), "error": "daily job already running", "finished_at": now_iso()}
    day = day or date.today()
    started = now_iso()
    try:
        if product and not ID_RE.match(product):
            raise ValueError("product id must use lowercase letters, numbers and dashes")
        if actor and not ID_RE.match(actor):
            raise ValueError("actor id must use lowercase letters, numbers and dashes")
        scan_payload: dict | None = None
        trend: dict | None = None
        if scan:
            scan_payload = trends.scan(limit=10)
            trends.write_scan(scan_payload, day, trends.TRENDS_DIR)
            if scan_payload.get("candidates"):
                top = scan_payload["candidates"][0]
                trend = {key: top.get(key) for key in (
                    "platform", "source", "link", "title", "author", "score",
                    "is_template", "matches_format",
                )}
        payload = campaign.build_day(day, product, actor)
        if trend:
            payload["trend"] = trend
        campaign.write_day(payload, campaign.OUT_DIR)
        pack_result: dict | None = None
        try:
            pack_payload = pack.build_pack(day, product=product, actor=actor)
            pack_files = pack.write_pack(pack_payload, campaign.OUT_DIR)
            # Pre-send gate: no item may be sent until this passes.
            gate = presend.check_pack(pack_payload)
            pack_result = {
                "ok": True,
                "ready_to_send": gate["ok"],
                "slots": pack_payload["slots"],
                "first_part": pack_payload["items"][0]["part"],
                "last_part": pack_payload["items"][-1]["part"],
                "presend": {
                    "ok": gate["ok"],
                    "checked": gate["checked"],
                    "failed": gate["failed"],
                    "approval": gate["approval"],
                },
                "files": {key: path.name for key, path in pack_files.items()},
            }
        except Exception as exc:
            pack_result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        youtube_result: dict | None = None
        if os.environ.get("YOUTUBE_UPLOAD_ON_DAILY", "0") != "0":
            try:
                youtube_result = youtube.upload_day(day.isoformat())
            except Exception as exc:
                youtube_result = {"ok": False, "uploaded": False, "error": type(exc).__name__}
        result = {
            "ok": True,
            "date": day.isoformat(),
            "started_at": started,
            "finished_at": now_iso(),
            "product": payload["product"]["name"],
            "actor": payload["actor"]["name"],
            "link": payload["product"]["link"],
            "warnings": payload.get("warnings", []),
            "trend": trend,
            "sources": (scan_payload or {}).get("sources", {}),
            "pack": pack_result,
        }
        if youtube_result is not None:
            result["youtube"] = youtube_result
    except Exception as exc:
        result = {
            "ok": False,
            "date": day.isoformat(),
            "started_at": started,
            "finished_at": now_iso(),
            "error": f"{type(exc).__name__}: {exc}" if not str(exc) else str(exc),
        }
    finally:
        JOB_LOCK.release()
    save_last(result)
    return result


def scheduler_loop(stop: threading.Event | None = None) -> None:
    """Daemon loop: run the daily job once per UTC day at RUN_HOUR_UTC:RUN_MINUTE_UTC."""
    stop = stop or threading.Event()
    with STATE_LOCK:
        SCHEDULER["enabled"] = True
    last_day: date | None = None
    last = load_last()
    if last and last.get("ok") and last.get("started_at"):
        try:
            last_day = date.fromisoformat(str(last["started_at"])[:10])
        except ValueError:
            last_day = None
    today = datetime.now(timezone.utc).date()
    if os.environ.get("SCHEDULER_ON_START", "1") != "0" and last_day != today:
        if not (campaign.OUT_DIR / f"{today.isoformat()}.md").is_file():
            run_daily(today)
            last_day = today
    while not stop.is_set():
        now = datetime.now(timezone.utc)
        hour, minute = run_time()
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if now >= target and last_day != now.date():
            last_day = now.date()
            run_daily(now.date())
            continue
        with STATE_LOCK:
            SCHEDULER["next_run_utc"] = next_run(now, hour, minute).strftime("%Y-%m-%dT%H:%M:%SZ")
            SCHEDULER["last_check_utc"] = now_iso()
        stop.wait(30)
    with STATE_LOCK:
        SCHEDULER["enabled"] = False
        SCHEDULER["next_run_utc"] = None


def start_scheduler() -> threading.Thread | None:
    if os.environ.get("ENABLE_SCHEDULER", "1") == "0":
        return None
    thread = threading.Thread(target=scheduler_loop, name="mmsx-scheduler", daemon=True)
    thread.start()
    return thread


if __name__ == "__main__":
    outcome = run_daily()
    print(json.dumps(outcome, indent=2, ensure_ascii=False))
    raise SystemExit(0 if outcome.get("ok") else 1)
