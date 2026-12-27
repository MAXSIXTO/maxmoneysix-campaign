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
    assert set(ALL_STAGES) == {"scout", "verify", "analyze", "produce", "publish"}
    print("PASS test_wants_and_state")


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


if __name__ == "__main__":
    test_parse_views()
    test_extract_youtube_videos()
    test_rank_candidates()
    test_wants_and_state()
    test_graph_compiles()
    test_publish_gate()
    print("All pipeline checks passed.")
