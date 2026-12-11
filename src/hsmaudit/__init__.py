"""HSM audit pipeline

Stages talk to each other through plain dicts.  The shapes below are part of
the public contract and must stay stable:

    Record = {"id": int, "epoch": int, "op": str, "session": str, "impact": str}
    Hit    = {"id": int, "epoch": int, "op": str, "session": str, "impact": str}
    Spec   = {"session": str, "min_impact": str, "since": int, "limit": int}

影响级别自轻到重为 low、medium、high、critical；下界取该序列里的一个名字。 A condition limit stops at 50.

Work is accounted in abstract units.  Every stage charges a unit for each item
it touches.  When a caller supplies a meter the stage charges that one,
otherwise it charges a throw-away meter; that keeps the accounting free of
module level state and reproducible from run to run.
"""

__all__ = ["Meter", "__version__"]

__version__ = "hsm-3"
VERSION = "hsm-3"

PHASES = ('low', 'medium', 'high', 'critical')
RANK = {name: position for position, name in enumerate(PHASES)}
PHASE_KEY = "impact"
ENTITY_KEY = "session"
FLOOR_KEY = "min_impact"
LIMIT_MAX = 50
POSITIONAL = ('id', 'epoch', 'op', 'session', 'impact')


class Meter:
    """Accumulates abstract work units."""

    __slots__ = ("ops",)

    def __init__(self):
        self.ops = 0

    def charge(self, units=1):
        units = int(units)
        if units > 0:
            self.ops += units

    def reset(self):
        self.ops = 0

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Meter(ops=%d)" % self.ops
