"""What to do when the same trouble comes back: notice it, try something else, see whether it helped, and keep that for everybody."""
import json
from pathlib import Path
from time import monotonic

from . import state


class Wits:
    """Troubles and the things to try are only names here. What helped is kept in one file for all agents of a world."""
    def __init__(self, path, me, clock=monotonic):
        self.path, self.me, self.clock = path and Path(path), me, clock
        self.seen = []  # (trouble, place, when), for as long as it counts.
        self.tried = {}  # Trouble -> what he tried for it lately, with the time.
        self.open = None  # The trouble he has to find a way around.
        self.trial = None  # What he tried last, until the same work shows whether it helped.
        self.asked = {}  # Troubles he could not solve, and when he said so.

    def lessons(self):
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))["lessons"]
            return {str(t): {str(o): dict(worked=[*map(str, e["worked"])], failed=[*map(str, e["failed"])]) for o, e in found.items()} for t, found in value.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {}

    def helps(self, trouble):
        """What has helped more often than not, the best first."""
        found = self.lessons().get(trouble, {})
        good = [o for o, e in found.items() if len(e["worked"]) > len(e["failed"])]
        return sorted(good, key=lambda o: len(found[o]["failed"])-len(found[o]["worked"]))

    def lately(self, trouble, rules):
        """What he tried for it, leaving out what is long ago."""
        now, kept = self.clock(), self.tried.get(trouble, {})
        self.tried[trouble] = {o: when for o, when in kept.items() if now-when < rules["forget_minutes"]*60}
        return self.tried[trouble]

    def trouble(self, trouble, place, work, rules):
        """Something went wrong. It is time for something else when it happens again and again, or at once when somebody knows what helps."""
        now = self.clock()
        if self.trial and self.trial["trouble"] == trouble and self.trial["work"] == work:
            self.settle(False)
        self.seen = [s for s in self.seen if now-s[2] < rules["minutes"]*60] + [(trouble, tuple(place), now)]
        same = sum(t == trouble and max(abs(a-b) for a, b in zip(p, place)) <= rules["near"] for t, p, _ in self.seen)
        known = [o for o in self.helps(trouble) if o not in self.lately(trouble, rules)]
        if (same >= rules["repeats"] or known) and now-self.asked.get(trouble, float("-inf")) >= rules["forget_minutes"]*60:
            self.open = dict(trouble=trouble, work=work, place=tuple(place))

    def choose(self, options, rules):
        """The next thing to try out of those that are possible here, and who found out that it helps. What failed more often comes last."""
        trouble = self.open["trouble"]
        found, lately = self.lessons().get(trouble, {}), self.lately(trouble, rules)
        left = [o for o in options if o not in lately]
        if not left:
            return None, None
        good = self.helps(trouble)

        def rank(option):
            entry = found.get(option)
            return (good.index(option) if option in good else len(good) if not entry else len(good)+len(entry["failed"])-len(entry["worked"])+1), options.index(option)

        best = min(left, key=rank)
        teachers = [who for who in found[best]["worked"] if who != self.me] if best in good else []
        return best, teachers[0] if teachers and self.me not in found[best]["worked"] else None

    def begin(self, option):
        """He tries it now. Whether it helped shows when the same work goes on."""
        self.tried.setdefault(self.open["trouble"], {})[option] = self.clock()
        self.trial = dict(self.open, option=option)

    def went_well(self, work):
        """This work is done without trouble. Return what helped, when he had tried something for it and nobody has told him before."""
        if not self.trial or self.trial["work"] != work:
            return None
        option = self.trial["option"]
        return option if self.settle(True) else None

    def settle(self, worked):
        """Write down whether it helped. Return whether it is new to him that it does."""
        trial, self.trial = self.trial, None
        if worked:
            self.seen = [s for s in self.seen if s[0] != trial["trouble"]]
            self.tried.pop(trial["trouble"], None)
        with state.locked(self.path):
            lessons = self.lessons()
            entry = lessons.setdefault(trial["trouble"], {}).setdefault(trial["option"], dict(worked=[], failed=[]))
            new = worked and self.me not in entry["worked"]
            entry["worked" if worked else "failed"] = [*entry["worked" if worked else "failed"], self.me][-20:]
            state.write(self.path, json.dumps(dict(version=1, lessons=lessons), indent=1) + "\n")
        return new

    def give_up(self):
        """Nothing is left to try. Only the owner can help, and he is asked once."""
        self.asked[self.open["trouble"]] = self.clock()
        self.open = None
