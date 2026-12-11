"""Extra checks covering the spec scenarios not fully exercised by bench."""
from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hsmaudit import Meter, index, pipeline  # noqa: E402

ENTITIES = ('sess-4a91', 'sess-77bd', 'sess-77bd', 'sess-01e2', 'sess-9c33',
            'sess-a0d7', 'sess-5f28', 'sess-c6b1', 'sess-2e40')
PHASES = ('low', 'medium', 'high', 'critical')
OPS = ('sign', 'verify', 'encrypt', 'decrypt', 'wrap', 'unwrap', 'derive', 'random')


def make_lines(seed, n):
    rng = random.Random(seed)
    epoch = 1700000000
    out = []
    for _ in range(n):
        epoch += rng.randint(17, 57)
        out.append("%d|%s|%s|%s" % (
            epoch, rng.choice(OPS), rng.choice(ENTITIES[:8]),
            rng.choices(PHASES, weights=(0.3, 0.4, 0.2, 0.1))[0]))
    return out


BAD = [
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


def specs(seed, n):
    rng = random.Random(seed)
    return [
        {"session": rng.choice(ENTITIES[:8]),
         "min_impact": rng.choice(PHASES),
         "since": rng.choice((1600000000, 1650000000, 1700000000)),
         "limit": rng.randint(1, 50)}
        for _ in range(n)
    ]


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        raise SystemExit(1)


lines = make_lines(99, 420)
noisy = lines[:197] + BAD[:5] * 3 + BAD[:4] + BAD[5:] + lines[197:]  # 24 malformed
assert len(noisy) == 444

# --- 拒收：24 条、分类计数、结论里无脏内容
st = pipeline.build(noisy)
rep = pipeline.summarize(st)
check("24 rejected, 420 accepted, reasons sum 24",
      rep["rejected"] == 24 and rep["accepted"] == 420
      and sum(rep["reject_reasons"].values()) == 24
      and len(rep["reject_reasons"]) >= 5)

# --- 越界条件整条挡掉：挡三轮，账面五项分毫不差
probe = pipeline.build(make_lines(7, 120))
snapshot = (pipeline.text(probe), index.serialize(probe["index"]),
            dict(probe["stats"]), probe["cache"].stats())
bad_specs = [
    {"session": "SESS-4A91", "min_impact": "low", "since": 1700000000, "limit": 5},
    {"session": "sess-4a91", "min_impact": "fatal", "since": 1700000000, "limit": 5},
    {"session": "sess-4a91", "min_impact": "low", "since": 1700000000, "limit": 0},
    {"session": "sess-4a91", "min_impact": "low", "since": 1700000000, "limit": 99},
    {"session": "sess-4a91", "min_impact": "low", "since": 1700000000, "limit": True},
    {"session": 7, "min_impact": "low", "since": 1700000000, "limit": 5},
    {"session": "sess-4a91", "min_impact": "low", "since": -1, "limit": 5},
    {"session": "sess-4a91", "min_impact": "low", "since": 1.5, "limit": 5},
    {"session": "sess-4a91", "min_impact": "low", "since": 1700000000},
    {"session": "sess-4a91", "min_impact": "low", "since": 1700000000,
     "limit": 5, "extra": 1},
    "not a condition",
    None,
    42,
]
for _ in range(3):
    for spec in bad_specs:
        ans = pipeline.search(probe, spec)
        check("rejected spec returns ok=False with reason",
              ans["ok"] is False and isinstance(ans.get("reason"), str)
              and ans["reason"])
after = (pipeline.text(probe), index.serialize(probe["index"]),
         dict(probe["stats"]), probe["cache"].stats())
check("three rounds of bad specs leave no trace", after == snapshot)
check("rejected request/hit counters untouched",
      probe["stats"]["requests"] == 0 and probe["stats"]["hits"] == 0)

# --- 容量 0/1/3/8：答案集合与排列完全一致；同一问跨容量无差别
qs = specs(17, 30)
answers = {}
for cap in (0, 1, 3, 8):
    s = pipeline.build(lines, capacity=cap)
    answers[cap] = [pipeline.search(s, q)["hits"] for q in qs]
check("identical answers across capacities 0/1/3/8",
      answers[0] == answers[1] == answers[3] == answers[8])

# 容量 0：永远 miss、不缓存，但答案不变
zero = pipeline.build(lines, capacity=0)
a = pipeline.search(zero, qs[0])
b = pipeline.search(zero, qs[0])
check("capacity 0 never caches yet answers identical",
      a == b and zero["cache"].stats()["size"] == 0
      and zero["cache"].hits == 0 and zero["cache"].misses == 2)

# --- 调用方篡改返回列表不影响后续
mut = pipeline.build(lines, capacity=8)
first = pipeline.search(mut, qs[1])["hits"]
ids_first = [h["id"] for h in first]
first.clear()
if ids_first:
    first.append({"id": 999999, "epoch": 1, "op": "sign",
                  "session": "x", "impact": "low"})
again = pipeline.search(mut, qs[1])["hits"]
check("caller mutation does not poison later answer (warm)",
      [h["id"] for h in again] == ids_first)
# 冷路径篡改：未缓存的容量 0 场景
mut0 = pipeline.build(lines, capacity=0)
f0 = pipeline.search(mut0, qs[2])["hits"]
ids0 = [h["id"] for h in f0]
f0.reverse()
f0.append({"id": -1})
g0 = pipeline.search(mut0, qs[2])["hits"]
check("caller mutation does not poison later answer (cold)",
      [h["id"] for h in g0] == ids0)

# --- 访问排布变化（同批 spec 不同顺序）答案逐条一致
base = pipeline.build(lines)
ref = [pipeline.search(base, q)["hits"] for q in qs]
shuf = qs[:]
random.Random(5).shuffle(shuf)
other = pipeline.build(lines)
got = {id(q): pipeline.search(other, q)["hits"] for q in shuf}
check("arrival order does not change answers",
      all(got[id(q)] == h for q, h in zip(qs, ref)))

# --- 连问两遍：编号一致，第二遍开销 <= 5%（8 个不同条件，容量 8 全驻留）
warm_specs = [
    {"session": ENTITIES[position % 3], "min_impact": PHASES[position % 4],
     "since": 1700000000, "limit": 5}
    for position in range(8)
]
warm_state = pipeline.build(lines, capacity=8)
m = warm_state["meter"]
before = m.ops
r1 = [pipeline.search(warm_state, q)["hits"] for q in warm_specs]
cold_cost = m.ops - before
before = m.ops
r2 = [pipeline.search(warm_state, q)["hits"] for q in warm_specs]
warm_cost = m.ops - before
check("repeat answers identical", r1 == r2)
check("warm cost within 5%% of cold (cold=%d warm=%d)" % (cold_cost, warm_cost),
      warm_cost <= cold_cost * 0.05)
check("second round is fully served from cache",
      warm_state["cache"].hits >= 8 and warm_cost == 0)
# --- 落盘还原：还原后追溯编号逐条一致；重新落盘字节一致
src = pipeline.build(lines)
data = index.serialize(src["index"])
restored = index.deserialize(data)
check("reserialize byte identical", index.serialize(restored) == data)
rs = pipeline.build(lines)
rs["index"] = restored
same = all(pipeline.search(rs, q)["hits"] == pipeline.search(src, q)["hits"]
           for q in qs[:20])
check("post-restore queries match id by id", same)

# --- 回放：同批两次，落盘字节与小结文本零差异
r_a = pipeline.build(lines)
r_b = pipeline.build(lines)
check("replay byte-identical payload and summary text",
      index.serialize(r_a["index"]) == index.serialize(r_b["index"])
      and pipeline.text(r_a) == pipeline.text(r_b))

# --- 准入/追溯两笔账独立
bm = Meter()
s = pipeline.build(noisy, meter=bm)
build_cost = bm.ops
qcost_before = s["meter"].ops
for q in qs:
    pipeline.search(s, q)
check("separate ledgers: build meter untouched by queries",
      bm.ops == build_cost and s["meter"].ops > qcost_before
      and build_cost <= 2625)

# --- 小结 11 项
expect = {'version', 'cache_hits', 'cache_misses', 'records', 'top_ops',
          'reject_reasons', 'accepted', 'sessions', 'requests', 'hits',
          'rejected'}
check("summary has exactly 11 fields", set(pipeline.summarize(s)) == expect)

# --- 被拒收内容不出现在任何结论
bad_ids_leak = any(
    any(h["id"] >= rep["records"] for h in pipeline.search(s, q)["hits"])
    for q in qs)
check("no rejected content in any answer", not bad_ids_leak)

print("\nALL EXTRA CHECKS PASSED")
