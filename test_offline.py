#!/usr/bin/env python3
"""Offline checks for the MAXMONEYSIX campaign. No network, no secrets."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import campaign
import jobs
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


def test_daily_job_offline() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        old_state, old_last, old_trends = jobs.STATE_DIR, jobs.LAST_FILE, trends.TRENDS_DIR
        old_scan, old_outdir = trends.scan, campaign.OUT_DIR
        fake = {
            "captured_at": "2026-12-25T06:00:00Z",
            "sources": {"tiktok": "ok"},
            "keyword": "",
            "candidates": [{
                "platform": "tiktok", "source": "explore:outfit", "link": "https://www.tiktok.com/@a/video/1",
                "title": "capcut outfit trend", "author": "a", "score": 91.5,
                "is_template": True, "matches_format": True,
            }],
        }
        jobs.STATE_DIR = root / "state"
        jobs.LAST_FILE = jobs.STATE_DIR / "last_daily.json"
        trends.TRENDS_DIR = root / "trends"
        campaign.OUT_DIR = root / "queue"
        trends.scan = lambda limit=10, keyword="": json.loads(json.dumps(fake))
        try:
            result = jobs.run_daily(date(2026, 12, 25))
            assert result["ok"] is True, result
            assert result["trend"]["link"] == "https://www.tiktok.com/@a/video/1"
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


def main() -> int:
    tests = [test_default_rotation, test_explicit_actor_and_product, test_fallback_and_bad_host, test_cli_and_outputs,
             test_store_host_allowlist, test_scheduler_next_run, test_daily_job_offline]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print(f"All {len(tests)} offline checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
