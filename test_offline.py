#!/usr/bin/env python3
"""Offline checks for the MAXMONEYSIX campaign. No network, no secrets."""

from __future__ import annotations

import csv
import io
import json
import os
from unittest.mock import patch
import subprocess
import sys
import tempfile
import urllib.parse
from datetime import date
from pathlib import Path

import campaign
import jobs
import pack
import youtube
import trends

HERE = Path(__file__).resolve().parent


def check_day(day: dict) -> None:
    assert day["product"]["link"].startswith("https://"), "link must be https"
    blob = json.dumps(day).lower()
    for bad in ("amazon.", "amzn.to", "tag=", "gear-verdict", "the-gear-verdict"):
        assert bad not in blob, f"forbidden host or tag found: {bad}"
    assert len(day["x_post"]) < 280, f"X post too long: {len(day['x_post'])}"
    assert "#ad" in day["x_post"].lower(), "X post needs #ad"
    assert day["product"]["link"] in day["x_post"], "X post needs product link"
    pin = day["pinterest"]
    assert len(pin["title"]) < 100, f"pin title too long: {len(pin['title'])}"
    assert pin["link"] == day["product"]["link"], "pin link mismatch"
    video = day["video"]
    assert 30 <= video["seconds"] <= 45, f"video length out of range: {video['seconds']}"
    assert "http" not in video["script"].lower(), "video script must not contain links"
    assert "paid link" in video["caption"].lower(), "video caption needs paid link"
    assert day["product"]["link"] in video["caption"], "video caption needs product link"


def test_default_rotation() -> None:
    days = [campaign.build_day(date(2026, 12, 22), None, None), campaign.build_day(date(2026, 12, 23), None, None)]
    for day in days:
        check_day(day)
    assert days[0]["actor"]["id"] == "maximo" and days[1]["actor"]["id"] == "maximo", "default actor should be Maximo"
    assert days[0]["product"]["link"].startswith("https://lareina.homes/products/"), "direct store product link"
    assert days[0]["product"]["id"] != days[1]["product"]["id"], "products should rotate by day"
    assert days[0]["product"]["image_url"].startswith("https://"), "product photo from store"
    assert "motion" in days[0]["video"]["shots"][0], "shot list needs motion"
    assert days[0]["video"]["video_prompt"], "video prompt missing"
    assert not any("missing" in w.lower() for w in days[0]["warnings"] if "actor" not in w.lower()), "only actor photo may be pending"


def test_explicit_actor_and_product() -> None:
    day = campaign.build_day(date(2026, 12, 24), "stay-blessed-tee-gold-sacred-art", "la-patrona")
    check_day(day)
    assert day["product"]["id"] == "stay-blessed-tee-gold-sacred-art"
    assert day["actor"]["id"] == "la-patrona"
    assert "Stay Blessed" in day["x_post"]
    assert "La Patrona" in day["video"]["script"]


def test_fallback_and_bad_host() -> None:
    original = campaign.load_products
    try:
        data = original()
        first = data["products"][0]["id"]
        data["products"][0]["product_url"] = ""
        data["products"][1]["product_url"] = "https://www.amazon.com/dp/B000000?tag=maxmoneysix-20"
        campaign.load_products = lambda path=campaign.PRODUCTS_PATH: data
        fallback = campaign.build_day(date(2026, 12, 22), first, "maximo")
        check_day(fallback)
        assert fallback["product"]["link"] == "https://lareina.homes/", "fallback to store home"
        assert any("Store product link missing" in w for w in fallback["warnings"]), "missing link warning"
        try:
            campaign.build_day(date(2026, 12, 22), data["products"][1]["id"], "maximo")
        except ValueError as exc:
            assert "must not contain Amazon or Gear Verdict" in str(exc)
        else:
            raise AssertionError("Amazon link should be rejected")
    finally:
        campaign.load_products = original


def test_cli_and_outputs() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        proc = subprocess.run(
            [sys.executable, str(HERE / "campaign.py"), "--date", "2026-12-24", "--out", str(out)],
            cwd=str(HERE), capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr
        data = json.loads((out / "2026-12-24.json").read_text(encoding="utf-8"))
        md = (out / "2026-12-24.md").read_text(encoding="utf-8")
        check_day(data)
        assert "MAXMONEYSIX daily campaign - 2026-12-24" in md
        assert "X / Twitter post" in md and "Pinterest pin" in md and "Short video" in md and "Pending inputs" in md
        assert "amazon.com" not in md.lower() and "amzn.to" not in md.lower()
        assert "the-gear-verdict" not in md.lower() and "tag=" not in md.lower()
        assert "#ad" in md


def test_store_host_allowlist() -> None:
    original = campaign.load_products
    try:
        data = original()
        first = data["products"][0]["id"]
        data["products"][0]["product_url"] = "https://evil.example/dp/x"
        campaign.load_products = lambda path=campaign.PRODUCTS_PATH: data
        day = campaign.build_day(date(2026, 12, 22), first, "maximo")
        check_day(day)
        assert day["product"]["link"] == "https://lareina.homes/", "foreign host must fall back to store home"
        assert day["product"]["link_is_fallback"] is True
        bad = json.loads(json.dumps(day))
        bad["product"]["link"] = "https://evil.example/dp/x"
        bad["product"]["product_url"] = "https://evil.example/dp/x"
        errors = campaign.validate_day(bad)
        assert any("lareina.homes" in e for e in errors), "validate_day must reject foreign host"
    finally:
        campaign.load_products = original


def test_scheduler_next_run() -> None:
    from datetime import datetime, timezone
    before = datetime(2026, 12, 25, 5, 0, tzinfo=timezone.utc)
    after = datetime(2026, 12, 25, 7, 0, tzinfo=timezone.utc)
    same_day = jobs.next_run(before, 6, 0)
    next_day = jobs.next_run(after, 6, 0)
    assert same_day == datetime(2026, 12, 25, 6, 0, tzinfo=timezone.utc), same_day
    assert next_day == datetime(2026, 12, 26, 6, 0, tzinfo=timezone.utc), next_day


@patch.dict(os.environ, {"YOUTUBE_UPLOAD_ON_DAILY": "1"})
def test_daily_job_offline() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        old_state, old_last, old_trends = jobs.STATE_DIR, jobs.LAST_FILE, trends.TRENDS_DIR
        old_scan, old_outdir = trends.scan, campaign.OUT_DIR
        fake = {
            "captured_at": "2026-12-25T06:00:00Z",
            "sources": {"youtube": "ok"},
            "keyword": "",
            "candidates": [{
                "platform": "youtube", "source": "explore:outfit", "link": "https://www.youtube.com/@a/video/1",
                "title": "capcut outfit trend", "author": "a", "score": 91.5,
                "is_template": True, "matches_format": True,
            }],
        }
        jobs.STATE_DIR = root / "state"
        jobs.LAST_FILE = jobs.STATE_DIR / "last_daily.json"
        trends.TRENDS_DIR = root / "trends"
        campaign.OUT_DIR = root / "queue"
        trends.scan = lambda limit=10, keyword="": json.loads(json.dumps(fake))
        old_upload = youtube.upload_day
        youtube.upload_day = lambda day, **kw: {"ok": True, "uploaded": False, "skipped": True, "date": day, "reason": "test"}
        try:
            result = jobs.run_daily(date(2026, 12, 25))
            assert result["ok"] is True, result
            assert result["youtube"]["skipped"] is True, "daily job should call the YouTube upload helper"
            assert result["pack"]["ok"] is True and result["pack"]["ready_to_send"] is True, result["pack"]
            assert (root / "queue" / "2026-12-25.pack.csv").is_file()
            assert result["trend"]["link"] == "https://www.youtube.com/@a/video/1"
            day = json.loads((root / "queue" / "2026-12-25.json").read_text(encoding="utf-8"))
            check_day(day)
            assert day["trend"]["score"] == 91.5
            md = (root / "queue" / "2026-12-25.md").read_text(encoding="utf-8")
            assert "Trend to copy" in md
            assert (root / "trends" / "2026-12-25.json").is_file()
            saved = jobs.load_last()
            assert saved["ok"] is True
        finally:
            jobs.STATE_DIR, jobs.LAST_FILE, trends.TRENDS_DIR = old_state, old_last, old_trends
            trends.scan, campaign.OUT_DIR = old_scan, old_outdir
            youtube.upload_day = old_upload


def test_pack_offline() -> None:
    payload = pack.build_pack(date(2027, 1, 2))
    slots = pack.slot_count()
    assert payload["slots"] == slots and len(payload["items"]) == slots
    parts = [item["part"] for item in payload["items"]]
    assert parts == list(range(parts[0], parts[0] + slots)), "series parts must be continuous"
    times = [item["post_at_utc"] for item in payload["items"]]
    assert times == sorted(times), "slot times must be in order"
    for item in payload["items"]:
        assert not pack.validate_item(item), pack.validate_item(item)
        video = item["video"]
        assert video["spoken_lines"][0] == item["hook"], "hook must open the video"
        assert video["spoken_lines"][-1] == pack.SIGNOFF, "exact sign-off must close the video"
        assert item["x_post"].count(item["product"]["link"]) == 1
        assert "#ad" in item["x_post"].lower()
    wide = pack.build_pack(date(2027, 1, 3), slots=pack.MAX_SLOTS)
    assert len(wide["items"]) == pack.MAX_SLOTS
    for item in wide["items"]:
        errors = pack.validate_item(item)
        assert not errors, (item["product"]["id"], errors)
    with tempfile.TemporaryDirectory() as tmp:
        paths = pack.write_pack(payload, Path(tmp))
        assert paths["json"].is_file() and paths["md"].is_file() and paths["csv"].is_file()
        rows = list(csv.DictReader(paths["csv"].open(encoding="utf-8")))
        assert len(rows) == 3 * slots
        assert {r["platform"] for r in rows} == {"x", "pinterest", "video"}
        md = paths["md"].read_text(encoding="utf-8")
        assert "PROHIBIDO Part" in md and "X / Twitter post" in md and "Pinterest pin" in md
        assert "amazon.com" not in md.lower() and "tag=" not in md.lower()


class FakeResponse:
    def __init__(self, payload=None, status=200):
        self.status = status
        self.code = status
        self._body = io.BytesIO(json.dumps(payload or {}).encode("utf-8"))

    def read(self, size=-1):
        return self._body.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_youtube_upload_and_duplicates() -> None:
    keys = [names[0] for names in youtube.NAMES.values()]
    old_env = {k: os.environ.get(k) for k in keys}
    real = (youtube._d1, youtube._token, youtube.start_session, youtube.send_file)
    rows: set[str] = set()

    def fake_d1(sql: str, params: list) -> dict:
        if sql.startswith("INSERT"):
            new = params[0] not in rows
            rows.add(params[0])
            return {"meta": {"changes": int(new)}}
        if sql.startswith("DELETE"):
            rows.discard(params[0])
        return {"meta": {"changes": 0}}

    def fail(*args, **kwargs):
        raise youtube.YouTubeError("boom")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        day = "2026-12-28"
        pack_payload = pack.build_pack(date(2026, 12, 28))
        link = pack_payload["items"][0]["product"]["link"]
        (root / f"{day}.pack.json").write_text(json.dumps(pack_payload), encoding="utf-8")
        (root / f"{day}.mp4").write_bytes(b"0123")
        (root / f"{day}.json").write_text(json.dumps({
            "product": {"name": "Tee", "link": link},
            "video": {"caption": f"Paid link. {link}"},
        }), encoding="utf-8")
        try:
            for key in keys:
                os.environ.pop(key, None)
            assert youtube.upload_day(day, root, root)["skipped"] is True
            for key in keys:
                os.environ[key] = "x"
            youtube._d1 = fake_d1
            youtube._token = lambda fields: {"access_token": "a"}
            original_verify = youtube.verify_channel
            youtube.verify_channel = lambda access: "test"
            tampered = json.loads(json.dumps(pack_payload))
            tampered["items"][0]["x_post"] = "no link, no disclosure"
            (root / f"{day}.pack.json").write_text(json.dumps(tampered), encoding="utf-8")
            blocked = youtube.upload_day(day, root, root)
            assert blocked["ok"] is False and blocked.get("blocked") is True and not rows, "pre-send gate must block upload"
            (root / f"{day}.pack.json").write_text(json.dumps(pack_payload), encoding="utf-8")
            youtube.start_session = fail
            assert youtube.upload_day(day, root, root)["ok"] is False and not rows, "claim released"
            youtube.start_session = lambda *a, **k: "https://www.googleapis.com/x"
            youtube.send_file = lambda *a, **k: {"id": "abc", "status": {"privacyStatus": "public"}}
            done = youtube.upload_day(day, root, root)
            assert done["uploaded"] is True and done["url"] == "https://youtu.be/abc"
            assert youtube.upload_day(day, root, root)["uploaded"] is False, "duplicate blocked"
            rows.clear()
            youtube.send_file = fail
            assert youtube.upload_day(day, root, root)["ok"] is False and rows, "ambiguous stays locked"
            rows.clear()
            youtube._d1 = fail
            assert youtube.upload_day(day, root, root)["uploaded"] is False, "no ledger, no upload"
        finally:
            youtube.verify_channel = original_verify
            youtube._d1, youtube._token, youtube.start_session, youtube.send_file = real
            for key, value in old_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def test_youtube_verify() -> None:
    keys = [names[0] for names in youtube.NAMES.values()]
    old_env = {k: os.environ.get(k) for k in keys}
    real = (youtube._token, youtube.verify_channel, youtube._analytics)
    try:
        for key in keys:
            os.environ.pop(key, None)
        try:
            youtube.verify_access()
        except youtube.YouTubeError as exc:
            assert "YOUTUBE_REFRESH_TOKEN" in str(exc)
        else:
            raise AssertionError("missing refresh token must fail")
        for key in keys:
            os.environ[key] = "x"
        youtube._token = lambda fields: {"access_token": "a"}
        youtube.verify_channel = lambda access: "UCtest"
        youtube._analytics = lambda access, channel: 42
        assert youtube.verify_access() == {
            "ok": True, "channel_id": "UCtest", "analytics": True, "views_7d": 42,
        }
        youtube._token = lambda fields: {}
        try:
            youtube.verify_access()
        except youtube.YouTubeError as exc:
            assert "access token" in str(exc)
        else:
            raise AssertionError("empty token exchange must fail")
    finally:
        youtube._token, youtube.verify_channel, youtube._analytics = real
        for key, value in old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def main() -> int:
    tests = [test_default_rotation, test_explicit_actor_and_product, test_fallback_and_bad_host, test_cli_and_outputs,
             test_store_host_allowlist, test_scheduler_next_run, test_daily_job_offline, test_pack_offline,
             test_youtube_upload_and_duplicates, test_youtube_verify]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print(f"All {len(tests)} offline checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
