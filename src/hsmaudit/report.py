"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: counters plus the per operation tally and the distinct session count.
Every value is derived from the state alone, so the same batch renders to the
same text on every run and on every machine; nothing here reads a clock or any
other outside source.
"""

from __future__ import annotations

import json

from . import ENTITY_KEY
from .ingest import OPS


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    records = state["records"]
    top_ops = {op: 0 for op in OPS}
    sessions = set()
    for record in records:
        top_ops[record["op"]] = top_ops.get(record["op"], 0) + 1
        sessions.add(record[ENTITY_KEY])
    cache = state["cache"]
    return {
        "version": state.get("version", "hsm-3"),
        "cache_hits": int(cache.hits),
        "cache_misses": int(cache.misses),
        "records": len(records),
        "top_ops": top_ops,
        "reject_reasons": dict(sorted(stats.get("reject_reasons", {}).items())),
        "accepted": int(stats.get("accepted", 0)),
        "sessions": len(sessions),
        "requests": int(stats.get("requests", 0)),
        "hits": int(stats.get("hits", 0)),
        "rejected": int(stats.get("rejected", 0)),
    }


def render(report):
    """Render a summary as deterministic text."""
    return json.dumps(report, sort_keys=True, indent=1)
