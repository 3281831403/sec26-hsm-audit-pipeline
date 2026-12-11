"""Public checks for the HSM audit pipeline.

The batch below is generated deterministically so a failure is reproducible.
Nothing here measures a budget; it pins the contract the counted targets are
built on: what a batch reports about itself, what a hit looks like, how the
impact floor narrows a result, that a returned payload round-trips, and that a
malformed line never reaches the record list.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hsmaudit import index, pipeline  # noqa: E402

ENTITIES = ('sess-4a91', 'sess-77bd', 'sess-01e2', 'sess-9c33', 'sess-a0d7', 'sess-5f28', 'sess-c6b1', 'sess-2e40')
VOCAB = ()
PHASES = ('low', 'medium', 'high', 'critical')
WEIGHTS = (0.3, 0.4, 0.2, 0.1)
RANK = {name: position for position, name in enumerate(PHASES)}
ENTITY_KEY = "session"
FLOOR_KEY = "min_impact"
CAPACITY = 4

EXPECTED_FIELDS = {'version', 'cache_hits', 'cache_misses', 'records', 'top_ops', 'reject_reasons', 'accepted', 'sessions', 'requests', 'hits', 'rejected'}
BODY_MAX = 0
EXTRA_MIN = 0
EXTRA_MAX = 0
OPS = ('sign', 'verify', 'encrypt', 'decrypt', 'wrap', 'unwrap', 'derive', 'random')


def row(epoch, entity, phase, extra="sign", body=""):
    return "%d|%s|%s|%s" % (epoch, extra, entity, phase)


def crafted_lines():
    """Eight rows for one session: the four newest sit below the floor."""
    session = ENTITIES[0]
    rows = []
    for offset, phase in (
        (100, PHASES[0]), (90, PHASES[0]), (80, PHASES[0]), (70, PHASES[0]),
        (60, PHASES[-1]), (50, PHASES[-1]), (40, PHASES[-1]), (30, PHASES[-1]),
    ):
        rows.append(row(1700000000 + offset, session, phase))
    return rows


def bad_lines():
    """Ten lines that must not survive intake."""
    return [
        "not-a-record-line",
        "1700000000|sign|sess-4a91",
        "170000000|sign|sess-4a91|low",
        "1500000000|sign|sess-4a91|low",
        "1700000000|fatal|sess-4a91|low",
        "1700000000|sign|SESS-4A91|low",
        "1700000000|sign|s4|low",
        "1700000000|sign|sess-4a91|severe",
        "1700000000|sign|sess-4a91",
        "1700000000|sign|sess-4a91|low|extra",
    ]


def make_lines(seed, n):
    """Deterministic batch of well formed lines."""
    rng = random.Random(seed)
    epoch = 1700000000
    lines = []
    for _ in range(n):
        epoch += rng.randint(17, 57)
        phase = rng.choices(PHASES, weights=WEIGHTS)[0]
        entity = rng.choice(ENTITIES)
        extra = rng.choice(OPS)
        body = ""
        lines.append(row(epoch, entity, phase, extra, body))
    return lines


def test_batch_counts_clean_and_malformed():
    lines = make_lines(11, 24) + bad_lines()[:5]
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["accepted"] == 24
    assert report["rejected"] == 5
    assert report["records"] == 24
    assert sum(report["reject_reasons"].values()) == 5


def test_payload_roundtrip_is_stable():
    lines = make_lines(12, 60)
    state = pipeline.build(lines)
    data = index.serialize(state["index"])
    assert isinstance(data, bytes) and data
    assert len(data) <= 30000
    assert index.serialize(index.deserialize(data)) == data


def test_order_floor_and_limit():
    lines = crafted_lines()
    state = pipeline.build(lines)
    spec = {
        ENTITY_KEY: ENTITIES[0],
        FLOOR_KEY: PHASES[2],
        "since": 1600000000,
        "limit": 2,
    }
    answer = pipeline.search(state, spec)
    assert answer["ok"] is True
    got = [hit["id"] for hit in answer["hits"]]
    assert got == [4, 5]
    assert all(RANK[hit["impact"]] >= RANK[PHASES[2]] for hit in answer["hits"])


def test_repeat_conditions_and_summary():
    lines = make_lines(13, 40)
    state = pipeline.build(lines)
    specs = [
        {
            ENTITY_KEY: ENTITIES[position % 3],
            FLOOR_KEY: PHASES[position % len(PHASES)],
            "since": 1600000000,
            "limit": 3,
        }
        for position in range(6)
    ]
    first = [pipeline.search(state, spec)["hits"] for spec in specs]
    second = [pipeline.search(state, spec)["hits"] for spec in specs]
    assert first == second
    report = pipeline.summarize(state)
    assert set(report) == EXPECTED_FIELDS
    assert report["cache_hits"] + report["cache_misses"] == 12
    assert report["version"] == "hsm-3"


def test_invalid_lines_and_conditions_refused():
    noisy = bad_lines()[:5]
    state = pipeline.build(noisy)
    report = pipeline.summarize(state)
    assert report["accepted"] == 0
    assert report["rejected"] == 5
    assert report["records"] == 0
    before = (pipeline.text(state), index.serialize(state["index"]))
    bad_specs = [
        {
            ENTITY_KEY: ENTITIES[0].upper(),
            FLOOR_KEY: PHASES[0],
            "since": 1600000000,
            "limit": 5,
        },
        {
            ENTITY_KEY: ENTITIES[1],
            FLOOR_KEY: "fatal",
            "since": 1600000000,
            "limit": 5,
        },
        {
            ENTITY_KEY: ENTITIES[1],
            FLOOR_KEY: PHASES[0],
            "since": 1600000000,
            "limit": 99,
        },
        "not a condition",
    ]
    for spec in bad_specs:
        answer = pipeline.search(state, spec)
        assert answer["ok"] is False
        assert isinstance(answer.get("reason"), str) and answer["reason"]
    assert (pipeline.text(state), index.serialize(state["index"])) == before
