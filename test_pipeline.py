#!/usr/bin/env python3
"""Offline checks for the pipeline package. No network, no secrets."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from pipeline.nodes import extract_youtube_videos, parse_views, rank_candidates, wants
from pipeline.state import ALL_STAGES, PipelineState


def test_parse_views():
    assert parse_views("1,234 views") == 1234
    assert parse_views("1.2M views") == 1200000
    assert parse_views("45K views") == 45000
    assert parse_views("") == 0
    assert parse_views("no digits") == 0
    print("PASS test_parse_views")


def test_extract_youtube_videos():
    data = {
        "contents": {"twoColumnSearchResultsRenderer": {"primaryContents": {"sectionListRenderer": {"contents": [
            {"itemSectionRenderer": {"contents": [
                {"videoRenderer": {"videoId": "abc12345678",
                 "title": {"runs": [{"text": "Viral Hoodie Short"}]},
                 "viewCountText": {"simpleText": "1.2M views"},
                 "ownerText": {"runs": [{"text": "MAXMONEYSIX"}]}}},
                {"videoRenderer": {"videoId": "abc12345678", "title": {"runs": [{"text": "duplicate"}]}}},
                {"videoRenderer": {"videoId": "zzz98765432",
                 "title": {"simpleText": "Plain Title"},
                 "viewCountText": {"simpleText": "5 views"}}},
            ]}}]} }}}}
    rows = extract_youtube_videos(data)
    assert len(rows) == 2, "dedupe by video_id inside extraction"
    first = next(r for r in rows if r["video_id"] == "abc12345678")
    assert first["title"] == "Viral Hoodie Short"
    assert first["views"] == 1200000
    assert first["author"] == "MAXMONEYSIX"
    assert first["link"] == "https://www.youtube.com/watch?v=abc12345678"
    assert first["rights"] == "research only"
    second = next(r for r in rows if r["video_id"] == "zzz98765432")
    assert second["title"] == "Plain Title" and second["views"] == 5
    print("PASS test_extract_youtube_videos")


def test_rank_candidates():
    rows = [
        {"video_id": "slow", "title": "lifetime king", "views": 9_000_000, "score": 88,
         "recent_views_per_hour": None},
        {"video_id": "hot", "title": "rising", "views": 40_000, "score": 55,
         "recent_views_per_hour": 1200.0},
        {"video_id": "cold", "title": "declining", "views": 500_000, "score": 70,
         "recent_views_per_hour": -5.0},
        {"video_id": "hot", "title": "rising dup", "views": 41_000, "score": 55,
         "recent_views_per_hour": 1300.0},
        {"video_id": "pw", "title": "playwright row", "views": 2_000_000, "score": 0,
         "recent_views_per_hour": None},
    ]
    ranked = rank_candidates(rows, top_n=4)
    assert len(ranked) == 4
    assert ranked[0]["video_id"] == "hot", "positive measured growth wins"
    assert ranked[0]["views"] == 41_000, "dedupe keeps richer row"
    assert ranked[0]["recent_views_per_hour"] == 1300.0
    assert ranked[1]["video_id"] == "slow", "lifetime score outranks no-score rows"
    assert ranked[2]["video_id"] == "pw", "measured decline sinks below unmeasured rows"
    assert ranked[3]["video_id"] == "cold", "negative velocity ranks last"
    assert rank_candidates([], top_n=5) == []
    print("PASS test_rank_candidates")


def test_wants_and_state():
    assert wants({}, "scout") is True, "missing stages means all"
    assert wants({"stages": None}, "publish") is True
    assert wants({"stages": ["scout"]}, "scout") is True
    assert wants({"stages": ["scout"]}, "publish") is False
    assert "stages" in PipelineState.__annotations__
    assert set(ALL_STAGES) == {"scout", "verify", "analyze", "produce", "render",
                               "publish", "measure"}
    print("PASS test_wants_and_state")


def test_build_hooks():
    from pipeline.hooks import FRAMEWORKS, build_hooks
    batch = build_hooks("Mexican Pride Crown Tee", "Maximo",
                        trend_title="Instagram brands", trend_views=519283,
                        patterns="cold open curiosity hook and delayed-payoff reveal")
    assert len(batch) == 5, "one hook per framework family"
    covered = {fw for h in batch for fw in h["frameworks"]}
    assert set(FRAMEWORKS) <= covered, f"all six frameworks must appear: {covered}"
    scores = [h["score"] for h in batch]
    assert scores == sorted(scores, reverse=True), "ranked by score"
    texts = " ".join(h["text"] for h in batch)
    assert "Mexican Pride Crown Tee" in texts and "Maximo" in texts
    assert all(h["text"] and len(h["text"]) <= 220 for h in batch)
    bare = build_hooks("Tee", "Maximo")
    assert max(h["score"] for h in batch) >= max(h["score"] for h in bare), \
        "pattern grounding raises the top score"
    print("PASS test_build_hooks")


def test_hook_ledger_roundtrip():
    import tempfile
    from pipeline.hooks import append_ledger, attach_measurement, build_hooks, read_ledger
    batch = build_hooks("Tee", "Maximo")
    with tempfile.TemporaryDirectory() as tmp:
        ledger = Path(tmp) / "hooks.jsonl"
        append_ledger("2026-12-27", batch, path=ledger)
        append_ledger("2026-12-28", batch[:2], path=ledger)
        rows = read_ledger(ledger)
        assert len(rows) == 7
        updated = attach_measurement(
            "2026-12-27", "vid123",
            {"views": 100, "avg_view_pct": 61.5}, path=ledger)
        assert updated == 5, "only that day's unmeasured rows"
        rows = read_ledger(ledger)
        day27 = [r for r in rows if r["day"] == "2026-12-27"]
        assert all(r["video_id"] == "vid123" and r["measured"]["views"] == 100
                   for r in day27)
        day28 = [r for r in rows if r["day"] == "2026-12-28"]
        assert all(r["measured"] is None for r in day28)
    print("PASS test_hook_ledger_roundtrip")


def test_build_scenes():
    from pipeline.render_video import build_scenes
    payload = {
        "product": {"name": "Mexican Pride Crown Tee",
                    "image_url": "https://example.com/tee.jpg",
                    "link": "https://lareina.homes/products/x"},
        "video": {
            "seconds": 32,
            "spoken_lines": ["Line one", "Line two", "CTA"],
            "shots": [
                {"on_screen": "Maximo x MAXMONEYSIX", "image_url": ""},
                {"on_screen": "Mexican Pride Crown Tee", "image_url": "https://example.com/p.jpg"},
            ],
        },
    }
    scenes = build_scenes(payload, hook_text="Wait for the last shot.")
    assert scenes[0]["kind"] == "hook"
    assert scenes[0]["caption"] == "Wait for the last shot."
    assert scenes[-1]["kind"] == "end"
    assert "PAID LINK" in scenes[-1]["caption"]
    assert "lareina.homes" in scenes[-1]["caption"]
    assert len(scenes) == 4, "hook + 2 shots + end"
    total = sum(s["duration"] for s in scenes)
    assert abs(total - 32) < 0.1, f"timeline sums to script length, got {total}"
    assert scenes[1]["image"] == payload["product"]["image_url"], \
        "empty actor photo falls back to product photo"
    assert all(s["caption"] and s["duration"] > 0 for s in scenes)
    short = build_scenes({**payload, "video": {**payload["video"], "seconds": 10}},
                         hook_text="Hook.")
    assert abs(sum(s["duration"] for s in short) - 10) < 0.1, "short timeline still sums"
    bare = build_scenes({"product": {"name": "Tee"}, "video": {}}, hook_text="")
    assert bare[0]["caption"] == "Tee", "no hook and no lines falls back to product name"
    print("PASS test_build_scenes")


def test_render_stage_gate():
    from pipeline.nodes import render
    assert render({"stages": ["scout"]}) == {}, "stage not requested stays untouched"
    result = render({"day": "2020-01-01"})
    assert result["render_result"]["ok"] is False, "missing queue file fails soft, no crash"
    assert "no queue file" in result["render_result"]["error"]
    print("PASS test_render_stage_gate")


def test_measure_gate():
    import os as _os
    from pipeline.nodes import measure
    assert measure({"stages": ["scout"]}) == {}, "stage not requested stays untouched"
    saved = {k: _os.environ.pop(k, None) for k in
             ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN",
              "LEDGER_SECRET", "RENDER_API_KEY")}
    _os.environ["MM6_AUTO_CREDS"] = "0"
    try:
        result = measure({"stages": ["measure"]})
        assert result["measure"]["skipped"] is True
        assert "env incomplete" in result["measure"]["reason"]
    finally:
        _os.environ.pop("MM6_AUTO_CREDS", None)
        for key, value in saved.items():
            if value is not None:
                _os.environ[key] = value
    print("PASS test_measure_gate")


def test_graph_compiles():
    from pipeline.graph import build_graph
    app = build_graph(checkpointer=None)
    assert app is not None
    result = app.invoke({
        "day": "2026-01-01",
        "stages": ["verify"],
        "publish_requested": False,
        "candidates": [{"video_id": "x", "views": 1, "score": 1}],
    })
    assert result["verified"] and result["verified"][0]["video_id"] == "x"
    assert result.get("queue") is None and result.get("publish_result") is None, \
        "stages not requested stay untouched"
    print("PASS test_graph_compiles")


def test_publish_gate():
    from pipeline.nodes import publish
    skipped = publish({"publish_requested": False, "day": "2026-01-01"})
    assert skipped["publish_result"]["skipped"] is True
    assert "--publish" in skipped["publish_result"]["reason"]
    print("PASS test_publish_gate")


def test_metadata_engine():
    from pipeline import metadata as m
    link = "https://lareina.homes/products/maxmoneysix-legacy-hustle-white-edition"
    payload = {
        "date": "2026-12-28",
        "brand": "MAXMONEYSIX",
        "product": {
            "id": "maxmoneysix-legacy-hustle-white-edition",
            "name": "MAXMONEYSIX LEGACY | HUSTLE — White Edition",
            "points": ["premium blank", "crown energy"],
            "link": link,
        },
    }
    md = m.build_metadata(payload)
    title = md["title"]
    assert len(title) <= 100, f"title too long: {len(title)}"
    assert title.endswith(" #shorts"), title
    assert "MAXMONEYSIX LEGACY | HUSTLE — White Edition" in title, title
    assert "<" not in title and ">" not in title and "\n" not in title
    assert isinstance(md["tags"], list) and md["tags"], "tags must be a non-empty list"
    assert all("#" not in t for t in md["tags"]), "API tags are plain keywords"
    total = sum(len(t) for t in md["tags"]) + len(md["tags"]) - 1
    assert total <= 500, f"tags exceed 500 chars: {total}"
    tags = md["hashtags"]
    assert 1 <= len(tags) <= 12 and all(t.startswith("#") for t in tags), tags
    desc = md["description"]
    assert desc.count(link) == 1, "store link exactly once"
    assert "Paid link" in desc, "disclosure present"
    assert len(desc.encode("utf-8")) <= 5000, "description byte cap"
    assert "<" not in desc and ">" not in desc
    assert "$89.99" in desc, "price looked up from products.json"
    assert md["type"] == "other" and md["vibe"] == "street", (md["type"], md["vibe"])
    again = m.build_metadata(payload)
    assert again == md, "same day is deterministic"
    print("PASS test_metadata_engine")


def test_metadata_inference():
    from pipeline import metadata as m
    assert m.infer_type({"category": "hoodie", "name": "X"}) == "hoodie"
    assert m.infer_type({"category": "tee", "name": "X"}) == "tee"
    assert m.infer_type({"category": "apparel", "name": "Boss Babe Hoodie"}) == "hoodie"
    assert m.infer_type({"category": "apparel", "name": "Crown Crest Tee"}) == "tee"
    assert m.infer_type({"category": "apparel", "name": "HUSTLE Edition"}) == "other"
    assert m.infer_vibe({"name": "I AM BARRIO ICONIC Tee"}) == "authentic"
    assert m.infer_vibe({"name": "LA REINA DEL CARTEL Hoodie"}) == "authentic"
    assert m.infer_vibe({"name": "Crown Crest Tee 3D Gold"}) == "luxury"
    assert m.infer_vibe({"name": "MAXMONEY SIX Crown Tee"}) == "street"
    print("PASS test_metadata_inference")


def test_metadata_rotation():
    from pipeline import metadata as m
    payload = {
        "date": "2026-01-01",
        "brand": "MAXMONEYSIX",
        "product": {"id": "none", "name": "Test Tee", "points": [], "link": ""},
    }
    titles = {m.build_metadata(payload, rot=r)["title"] for r in range(6)}
    assert len(titles) == 6, f"rotation must vary the hook: {len(titles)}"
    print("PASS test_metadata_rotation")


if __name__ == "__main__":
    test_parse_views()
    test_extract_youtube_videos()
    test_rank_candidates()
    test_wants_and_state()
    test_build_hooks()
    test_hook_ledger_roundtrip()
    test_build_scenes()
    test_render_stage_gate()
    test_graph_compiles()
    test_publish_gate()
    test_measure_gate()
    test_metadata_engine()
    test_metadata_inference()
    test_metadata_rotation()
    print("All pipeline checks passed.")
