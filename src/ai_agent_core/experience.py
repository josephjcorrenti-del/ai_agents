"""What an agent has tried and how it went. It adds to the rules of the game and never overrides them."""
import json
import os
from pathlib import Path


class Experience:
    def __init__(self, path=None):
        self.path, self.known = path and Path(path), {}
        if self.path:
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
                self.known = {str(k): {f: int(v.get(f, 0)) for f in ("worked", "failed", "hurt", "best")} for k, v in value["known"].items()}
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                self.known = {}

    def tried(self, what):
        return self.known.get(what, dict(worked=0, failed=0, hurt=0, best=0))

    def record(self, what, worked, hurt=0, size=0):
        """Remember one attempt. Return True when something worked for the first time."""
        entry = self.known.setdefault(what, dict(self.tried(what)))
        first = worked and not entry["worked"]
        entry["worked" if worked else "failed"] += 1
        entry["hurt"] += hurt
        if worked:
            entry["best"] = max(entry["best"], size)
        self.save()
        return first

    def trouble(self, what):
        """From 0, never a problem, to 1, never worked. Injuries weigh double."""
        entry = self.tried(what)
        bad = entry["failed"] + 2*(entry["hurt"] > 0)
        return bad / (bad + entry["worked"]) if bad else 0

    def avoid(self, what):
        entry = self.tried(what)
        return entry["failed"] >= 3 and not entry["worked"] or entry["hurt"] >= 6

    def reach(self, what, first, most):
        """How far to go. Starts small and doubles with what has worked."""
        return 0 if self.avoid(what) else min(most, max(first, 2*self.tried(what)["best"]))

    def save(self):
        if self.path:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            draft = self.path.with_suffix(".tmp")
            draft.write_text(json.dumps(dict(version=1, known=self.known), indent=1) + "\n", encoding="utf-8")
            os.replace(draft, self.path)
