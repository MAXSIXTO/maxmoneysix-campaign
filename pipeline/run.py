"""Run the MAXMONEYSIX pipeline.

  python -m pipeline.run                    full research pass (no upload)
  python -m pipeline.run --stage scout      one stage only
  python -m pipeline.run --publish          research pass + YouTube upload
  python -m pipeline.run --date 2026-12-27  pin the queue date
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date

from .graph import build_graph, make_checkpointer
from .state import ALL_STAGES

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser(description="MAXMONEYSIX LangGraph pipeline")
    parser.add_argument("--date", default=date.today().isoformat(), help="queue date YYYY-MM-DD")
    parser.add_argument("--stage", choices=["all", *ALL_STAGES], default="all")
    parser.add_argument("--publish", action="store_true",
                        help="allow the publish node to upload (default: research only)")
    parser.add_argument("--top", type=int, default=10, help="verified candidates to keep")
    args = parser.parse_args()

    stages = None if args.stage == "all" else [args.stage]
    initial = {
        "day": args.date,
        "stages": stages,
        "publish_requested": bool(args.publish),
        "candidates": [], "verified": [], "scout_log": [],
        "patterns": "", "analyze_error": None, "pending_path": None,
        "queue": None, "hooks": None, "render_result": None,
        "publish_result": None, "measure": None, "measure_error": None,
    }

    app = build_graph(checkpointer=make_checkpointer())
    config = {"configurable": {"thread_id": f"mm6-{args.date}"}}
    final = app.invoke(initial, config)

    verified = final.get("verified") or []
    hooks = final.get("hooks") or {}
    report = {
        "day": args.date,
        "stage": args.stage,
        "scout": final.get("scout_log") or [],
        "candidates_total": len(final.get("candidates") or []),
        "verified_top": [
            {"video_id": r.get("video_id"), "title": (r.get("title") or "")[:70],
             "views": r.get("views"), "recent_views_per_hour": r.get("recent_views_per_hour"),
             "score": r.get("score")}
            for r in verified[:3]
        ],
        "patterns_chars": len(final.get("patterns") or ""),
        "analyze_error": final.get("analyze_error"),
        "pending": final.get("pending_path"),
        "queue": final.get("queue"),
        "hooks": {
            "primary": (hooks.get("primary") or {}).get("text"),
            "variants": len(hooks.get("variants") or []),
        } if hooks else None,
        "render": final.get("render_result"),
        "publish": final.get("publish_result"),
        "measure": final.get("measure"),
        "measure_error": final.get("measure_error"),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if final.get("analyze_error") and not final.get("patterns"):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
