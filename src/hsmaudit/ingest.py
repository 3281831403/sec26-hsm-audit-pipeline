"""Intake for one pipe separated line per hardware operation.

A line has four segments: epoch, operation code, session handle and impact
class.  Intake is strict: a line is only accepted when every segment matches
the documented shape, otherwise it is rejected with a reason code naming the
first segment that failed.  Rejected lines never receive an id, never reach the
record list and never appear in any later answer.

Each examined line costs one unit, whether it is accepted or rejected.
"""

from __future__ import annotations

import re

from . import ENTITY_KEY, Meter, PHASES

DELIM = "|"
FIELDS = 4
EPOCH_MIN = 1600000000
EPOCH_MAX = 1900000000

EPOCH_RE = re.compile(r"[0-9]{10}\Z")
ENTITY_RE = re.compile(r"[a-z][a-z0-9-]{3,19}")

OPS = ('sign', 'verify', 'encrypt', 'decrypt', 'wrap', 'unwrap', 'derive', 'random')


def normalise(text):
    """Collapse runs of whitespace inside a text field."""
    return " ".join(text.split())


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the
    number of lines dropped for it; ids are assigned in acceptance order
    starting at 0.  Every examined line is charged one unit.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        if not isinstance(line, str):
            _bump(reasons, "bad_fields")
            continue
        parts = line.strip().split(DELIM)
        if len(parts) != FIELDS:
            _bump(reasons, "bad_fields")
            continue
        epoch_text, op, session, impact = parts
        if not EPOCH_RE.match(epoch_text):
            _bump(reasons, "bad_epoch")
            continue
        epoch = int(epoch_text)
        if not EPOCH_MIN <= epoch <= EPOCH_MAX:
            _bump(reasons, "bad_epoch_range")
            continue
        if op not in OPS:
            _bump(reasons, "bad_op")
            continue
        if not ENTITY_RE.match(session):
            _bump(reasons, "bad_session")
            continue
        if impact not in PHASES:
            _bump(reasons, "bad_impact")
            continue
        records.append(
            {
                "id": len(records),
                "epoch": epoch,
                "op": op,
                ENTITY_KEY: session,
                "impact": impact,
            }
        )
    return records, reasons
