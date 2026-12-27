from __future__ import annotations

from typing import TypedDict

ALL_STAGES = ["scout", "verify", "analyze", "produce", "render", "publish", "measure"]


class PipelineState(TypedDict, total=False):
    day: str
    stages: list[str]              # subset of ALL_STAGES to run; None/missing = all
    publish_requested: bool        # True only via --publish
    candidates: list[dict]         # raw rows from every scout lane
    verified: list[dict]           # deduped, ranked, top-N
    scout_log: list[dict]          # per-lane status (counts or errors)
    patterns: str                  # graphify query output (pattern grounding)
    analyze_error: str | None
    pending_path: str | None       # pattern-library/pending/<day>.json
    queue: dict | None             # produce result (queue files written)
    hooks: dict | None             # hook factory: primary + 5 variants
    render_result: dict | None     # ffmpeg Short built from the queue
    publish_result: dict | None    # youtube.upload_day result or skip reason
    measure: dict | None           # our-channel performance (analytics report)
    measure_error: str | None
