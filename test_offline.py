#!/usr/bin/env python3
"""Offline checks for the MAXMONEYSIX campaign. No network, no secrets."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import urllib.parse
from datetime import date
from pathlib import Path

import campaign
import jobs
import tiktok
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
        old_upload = tiktok.upload_day
        tiktok.upload_day = lambda day, **kw: {"ok": True, "uploaded": False, "skipped": True, "date": day, "reason": "test"}
        try:
            result = jobs.run_daily(date(2026, 12, 25))
            assert result["ok"] is True, result
            assert result["tiktok"]["skipped"] is True, "daily job should call the TikTok upload helper"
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
            tiktok.upload_day = old_upload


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


def test_tiktok_upload_flow() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        day = "2026-12-26"
        link = "https://lareina.homes/products/test-product"
        caption = "Paid link. Maximo in the test hoodie. Shop here: " + link
        (root / f"{day}.json").write_text(json.dumps({
            "product": {"link": link},
            "video": {"caption": caption},
        }), encoding="utf-8")
        video = root / f"{day}.mp4"
        video.write_bytes(b"0123456789")

        env_keys = ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REDIRECT_URI",
                    "TIKTOK_REFRESH_TOKEN", "RENDER_API_KEY", "RENDER_SERVICE_ID")
        old_env = {k: os.environ.get(k) for k in env_keys}
        old_token_file, old_latest_file, old_open = tiktok.TOKEN_FILE, tiktok.LATEST_FILE, tiktok._urlopen
        calls = []
        upload_calls = []

        def fake_open(request, timeout=60):
            url = request.full_url
            calls.append(url)
            if url == tiktok.TOKEN_URL:
                fields = dict(urllib.parse.parse_qsl(request.data.decode("utf-8")))
                assert fields["grant_type"] == "refresh_token"
                assert fields["refresh_token"] == "r1"
                assert fields["client_key"] == "ck" and fields["client_secret"] == "cs"
                return FakeResponse({"access_token": "a2", "expires_in": 7200, "refresh_token": "r2",
                                     "refresh_expires_in": 15552000, "open_id": "o1"})
            if url == tiktok.INBOX_INIT_URL:
                assert request.get_header("Authorization") == "Bearer a2"
                body = json.loads(request.data.decode("utf-8"))
                assert body == {"source_info": {"source": "FILE_UPLOAD", "video_size": 10,
                                               "chunk_size": 10, "total_chunk_count": 1}}, body
                return FakeResponse({"data": {"publish_id": "p1", "upload_url": "https://upload.test/one"},
                                     "error": {"code": "ok"}})
            if url == "https://upload.test/one":
                upload_calls.append(request)
                return FakeResponse(status=201)
            if url == tiktok.STATUS_URL:
                body = json.loads(request.data.decode("utf-8"))
                assert body == {"publish_id": "p1"}
                return FakeResponse({"data": {"status": "SEND_TO_USER_INBOX"}, "error": {"code": "ok"}})
            raise AssertionError("unexpected URL: " + url)

        try:
            tiktok.TOKEN_FILE = root / "state" / "tiktok_token.json"
            tiktok.LATEST_FILE = root / "state" / "tiktok_latest.json"
            tiktok._urlopen = fake_open
            os.environ["TIKTOK_CLIENT_KEY"] = "ck"
            os.environ["TIKTOK_CLIENT_SECRET"] = "cs"
            os.environ["TIKTOK_REDIRECT_URI"] = "https://example.test/tiktok/callback"
            os.environ["TIKTOK_REFRESH_TOKEN"] = "r1"
            os.environ.pop("RENDER_API_KEY", None)
            os.environ.pop("RENDER_SERVICE_ID", None)

            result = tiktok.upload_day(day, video_dir=root, queue_dir=root)
            assert result["ok"] is True and result["uploaded"] is True, result
            assert result["store_link"] == link
            assert result["caption"] == caption
            assert "caption" in result["caption_note"].lower()
            assert result["status"] == "SEND_TO_USER_INBOX"
            assert len(upload_calls) == 1
            headers = upload_calls[0].header_items()
            header_map = {k.lower(): v for k, v in headers}
            assert header_map["content-type"] == "video/mp4"
            assert header_map["content-range"] == "bytes 0-9/10"
            assert header_map["content-length"] == "10"
            assert upload_calls[0].data == b"0123456789"
            state = json.loads((root / "state" / "tiktok_token.json").read_text(encoding="utf-8"))
            assert state["refresh_token"] == "r2", "rotated refresh token must be saved"
            assert state["access_token"] == "a2"
            saved = tiktok.latest()
            assert saved["publish_id"] == "p1" and saved["uploaded"] is True
            assert calls.count(tiktok.TOKEN_URL) == 1
            assert tiktok.access_token() == "a2", "cached access token should be reused"
            assert calls.count(tiktok.TOKEN_URL) == 1
        finally:
            tiktok.TOKEN_FILE, tiktok.LATEST_FILE, tiktok._urlopen = old_token_file, old_latest_file, old_open
            for key, value in old_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def test_tiktok_chunking() -> None:
    assert tiktok.choose_chunks(10) == (10, 1)
    assert tiktok.choose_chunks(64_000_000) == (64_000_000, 1)
    assert tiktok.choose_chunks(64_000_001) == (32_000_000, 2)
    assert tiktok.choose_chunks(100_000_123) == (32_000_000, 3)
    chunk_size, count = tiktok.choose_chunks(4 * 1024 * 1024 * 1024)
    assert count == (4 * 1024 * 1024 * 1024) // chunk_size and count <= 1000
    for bad in (0, -5, tiktok.MAX_VIDEO_SIZE + 1):
        try:
            tiktok.choose_chunks(bad)
        except tiktok.TikTokError:
            pass
        else:
            raise AssertionError(f"size {bad} should be rejected")


def test_tiktok_skips_and_bad_caption() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        day = "2026-12-26"
        old_env = {k: os.environ.get(k) for k in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET",
                                                 "TIKTOK_REDIRECT_URI", "TIKTOK_REFRESH_TOKEN")}
        old_token_file, old_latest_file = tiktok.TOKEN_FILE, tiktok.LATEST_FILE
        try:
            tiktok.TOKEN_FILE = root / "state" / "tiktok_token.json"
            tiktok.LATEST_FILE = root / "state" / "tiktok_latest.json"
            for key in old_env:
                os.environ.pop(key, None)
            skipped = tiktok.upload_day(day, video_dir=root, queue_dir=root)
            assert skipped["ok"] is True and skipped["uploaded"] is False and skipped["skipped"] is True
            os.environ["TIKTOK_CLIENT_KEY"] = "ck"
            os.environ["TIKTOK_CLIENT_SECRET"] = "cs"
            os.environ["TIKTOK_REDIRECT_URI"] = "https://example.test/tiktok/callback"
            os.environ["TIKTOK_REFRESH_TOKEN"] = "r1"
            skipped = tiktok.upload_day(day, video_dir=root, queue_dir=root)
            assert skipped["skipped"] is True and "No daily video" in skipped["reason"]
            (root / f"{day}.mp4").write_bytes(b"0123456789")
            link = "https://lareina.homes/products/test-product"
            (root / f"{day}.json").write_text(json.dumps({
                "product": {"link": link},
                "video": {"caption": "No link here and no disclosure."},
            }), encoding="utf-8")
            bad = tiktok.upload_day(day, video_dir=root, queue_dir=root)
            assert bad["ok"] is False and bad["uploaded"] is False
            assert "link" in bad["error"].lower()
        finally:
            tiktok.TOKEN_FILE, tiktok.LATEST_FILE = old_token_file, old_latest_file
            for key, value in old_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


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

    def fail(*args):
        raise youtube.YouTubeError("boom")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        day = "2026-12-28"
        link = "https://lareina.homes/products/test-product"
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
            youtube.start_session = fail
            assert youtube.upload_day(day, root, root)["ok"] is False and not rows, "claim released"
            youtube.start_session = lambda *a: "https://www.googleapis.com/x"
            youtube.send_file = lambda *a: {"id": "abc", "status": {"privacyStatus": "public"}}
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
            youtube._d1, youtube._token, youtube.start_session, youtube.send_file = real
            for key, value in old_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def main() -> int:
    tests = [test_default_rotation, test_explicit_actor_and_product, test_fallback_and_bad_host, test_cli_and_outputs,
             test_store_host_allowlist, test_scheduler_next_run, test_daily_job_offline,
             test_tiktok_upload_flow, test_tiktok_chunking, test_tiktok_skips_and_bad_caption,
             test_youtube_upload_and_duplicates]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print(f"All {len(tests)} offline checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
