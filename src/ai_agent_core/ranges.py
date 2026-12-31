"""How far somebody may go, in steps. A wider step opens when the last one has nothing left to offer and the equipment is good enough."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import state


class Ranges:
    """`first` tells how far each kind of trip goes for everybody. `steps` maps each kind to the wider ones, the narrowest first: dicts with `far`
    and the `tier` they take. `tiers` are the levels, the lowest first."""
    def __init__(self, first, steps, tiers, path=None):
        self.path, self.at, self.until = path and Path(path), {}, None
        self.set(first, steps, tiers)
        if self.path:
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
                at = {str(kind): int(n) for kind, n in value["at"].items() if kind in steps}
                until = value.get("until") and datetime.fromisoformat(value["until"]).astimezone(timezone.utc)
                self.at, self.until = at, until
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass

    def set(self, first, steps, tiers):
        """Go by these steps from now on. How many somebody has taken stays."""
        self.tiers = list(tiers)
        self.steps = {kind: [dict(far=far, tier=self.tiers[0]), *(s for s in steps[kind] if s["far"] > far)] for kind, far in first.items()}

    def save(self):
        if self.path:
            state.write(self.path, json.dumps(dict(version=1, at=self.at, until=self.until and self.until.isoformat(timespec="seconds"))) + "\n")

    def step(self, kind):
        return min(max(0, self.at.get(kind, 0)), len(self.steps[kind])-1)

    def far(self, kind):
        """How far he may go now."""
        return self.steps[kind][self.step(kind)]["far"]

    def next(self, kind, tier, now=None):
        """How far he might go one step further on, or None when there is no further step, he lacks the equipment, or he was in trouble lately."""
        n = self.step(kind)+1
        if n >= len(self.steps[kind]) or self.until and (now or datetime.now(timezone.utc)) < self.until:
            return None
        return self.steps[kind][n]["far"] if self.tiers.index(tier) >= self.tiers.index(self.steps[kind][n]["tier"]) else None

    def widen(self, kind, tier, now=None):
        """Take one step further, if he may. Return how far that is, or None."""
        if (far := self.next(kind, tier, now)) is not None:
            self.at[kind] = self.step(kind)+1
            self.save()
        return far

    def hold(self, minutes, now=None):
        """After trouble nothing gets wider for a while."""
        self.until = (now or datetime.now(timezone.utc))+timedelta(minutes=minutes)
        self.save()
