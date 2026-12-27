from __future__ import annotations

from pathlib import Path

from langgraph.graph import END, START, StateGraph

from . import nodes
from .state import PipelineState

ROOT = Path(__file__).resolve().parent.parent
STATE_DB = ROOT / "pipeline" / "state" / "checkpoints.db"


def make_checkpointer():
    """SQLite checkpointer when the package is present, else None (one-shot run)."""
    try:
        import sqlite3
        from langgraph.checkpoint.sqlite import SqliteSaver
        STATE_DB.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(STATE_DB, check_same_thread=False)
        return SqliteSaver(conn)
    except Exception:
        return None


def build_graph(checkpointer=None) -> "StateGraph":
    graph = StateGraph(PipelineState)
    graph.add_node("scout", nodes.scout)
    graph.add_node("verify", nodes.verify)
    graph.add_node("analyze", nodes.analyze)
    graph.add_node("produce", nodes.produce)
    graph.add_node("render", nodes.render)
    graph.add_node("publish", nodes.publish)
    graph.add_node("measure", nodes.measure)
    graph.add_edge(START, "scout")
    graph.add_edge("scout", "verify")
    graph.add_edge("verify", "analyze")
    graph.add_edge("analyze", "produce")
    graph.add_edge("produce", "render")
    graph.add_edge("render", "publish")
    graph.add_edge("publish", "measure")
    graph.add_edge("measure", END)
    return graph.compile(checkpointer=checkpointer)
