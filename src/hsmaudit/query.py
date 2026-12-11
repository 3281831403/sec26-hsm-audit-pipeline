"""Condition checks and hit assembly.

A condition carries a session, an impact floor, a starting epoch and a limit.
Validation is strict and happens before any state is touched: a rejected
condition costs nothing and leaves no trace.  Assembly reads only the
postings of the named session, applies the floor first, orders the survivors
newest first (id breaks epoch ties) and then truncates to the limit, which is
exactly the documented semantics.

On a cache miss every posting examined costs one unit; a cache hit answers
from the stored copy and costs no record units.
"""

from __future__ import annotations

from . import ENTITY_KEY, FLOOR_KEY, LIMIT_MAX, POSITIONAL, RANK, Meter
from .ingest import ENTITY_RE

REQUIRED_KEYS = frozenset((ENTITY_KEY, FLOOR_KEY, "since", "limit"))


def validate(spec):
    """Return ``(ok, reason)`` for a condition."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if frozenset(spec) != REQUIRED_KEYS:
        return False, "bad_fields"
    entity = spec[ENTITY_KEY]
    if not isinstance(entity, str) or not ENTITY_RE.match(entity):
        return False, "bad_session"
    floor = spec[FLOOR_KEY]
    if not isinstance(floor, str) or floor not in RANK:
        return False, "bad_floor"
    since = spec["since"]
    if isinstance(since, bool) or not isinstance(since, int) or since < 0:
        return False, "bad_since"
    limit = spec["limit"]
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= LIMIT_MAX:
        return False, "bad_limit"
    return True, ""


def _hit(record):
    return {name: record[name] for name in POSITIONAL}


def run(index, cache, spec, meter=None):
    """Assemble the hits for an already validated condition."""
    meter = meter if meter is not None else Meter()
    entity = spec[ENTITY_KEY]
    floor_rank = RANK[spec[FLOOR_KEY]]
    since = spec["since"]
    limit = spec["limit"]
    key = (entity, floor_rank, since, limit)
    cached = cache.get(key)
    if cached is not None:
        return cached
    records = index["records"]
    chosen = []
    for identifier in index["postings"].get(entity, ()):
        meter.charge(1)
        record = records[identifier]
        if record["epoch"] < since or RANK[record["impact"]] < floor_rank:
            continue
        chosen.append(_hit(record))
    chosen.sort(key=lambda hit: (-hit["epoch"], hit["id"]))
    hits = chosen[:limit]
    cache.put(key, hits)
    return [dict(hit) for hit in hits]
