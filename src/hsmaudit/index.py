"""Lookup structures over accepted records.

Postings are filed under session so a condition only walks the records that
belong to the session it asks about.  Impact names are mapped through the
shared rank table, so floor comparisons are plain integer comparisons.

Serialisation is a compact, fully deterministic binary format: every byte is
derived from the records, so two builds of the same batch produce byte
identical output and a round trip restores an index that answers identically.

One unit is charged per record filed.
"""

from __future__ import annotations

import struct

from . import ENTITY_KEY, PHASES, PHASE_KEY, RANK, Meter

_MAGIC = b"HSA3"
_HEADER = struct.Struct(">4sII")
_RECORD = struct.Struct(">II")


def rank_of(name):
    """Numeric rank for an impact name; unknown names sort with the lowest."""
    return RANK.get(name, 0)


def _structure(records, postings):
    return {
        "records": records,
        "postings": postings,
    }


def build(records, meter=None):
    """Build the lookup structures; one unit is charged per record filed."""
    meter = meter if meter is not None else Meter()
    postings = {}
    for record in records:
        meter.charge(1)
        postings.setdefault(record[ENTITY_KEY], []).append(record["id"])
    return _structure(records, postings)


def _pack_text(text):
    raw = text.encode("utf-8")
    return struct.pack(">I", len(raw)) + raw


def serialize(index):
    """Write the lookup structures out as deterministic bytes."""
    records = sorted(
        (dict(record) for record in index["records"]),
        key=lambda record: record["id"],
    )
    chunks = [_HEADER.pack(_MAGIC, len(records), 1)]
    for record in records:
        chunks.append(
            _RECORD.pack(record["id"], record["epoch"])
            + _pack_text(record["op"])
            + _pack_text(record[ENTITY_KEY])
            + _pack_text(record[PHASE_KEY])
        )
    return b"".join(chunks)


def _unpack_text(data, offset):
    (length,) = struct.unpack_from(">I", data, offset)
    offset += 4
    text = data[offset:offset + length].decode("utf-8")
    return text, offset + length


def deserialize(data):
    """Rebuild lookup structures from :func:`serialize` output."""
    if not isinstance(data, (bytes, bytearray)) or len(data) < _HEADER.size:
        raise ValueError("unknown payload")
    magic, count, version = _HEADER.unpack_from(data, 0)
    if magic != _MAGIC or version != 1:
        raise ValueError("unknown payload")
    offset = _HEADER.size
    records = []
    for _ in range(count):
        identifier, epoch = _RECORD.unpack_from(data, offset)
        offset += _RECORD.size
        op, offset = _unpack_text(data, offset)
        session, offset = _unpack_text(data, offset)
        impact, offset = _unpack_text(data, offset)
        records.append(
            {
                "id": identifier,
                "epoch": epoch,
                "op": op,
                ENTITY_KEY: session,
                PHASE_KEY: impact,
            }
        )
    if offset != len(data):
        raise ValueError("trailing bytes")
    postings = {}
    for record in records:
        postings.setdefault(record[ENTITY_KEY], []).append(record["id"])
    return _structure(records, postings)
