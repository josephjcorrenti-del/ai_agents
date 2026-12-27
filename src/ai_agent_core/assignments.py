"""Orders the planner keeps in mind until they are done, across interruptions and restarts."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path


class Assignments:
    def __init__(self, path=None, queued=("chart",)):
        self.queued = queued  # Kinds of orders of which the newest goes first and the others wait for it.
        self.path, self.items = path and Path(path), []
        if self.path:
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
                self.items = [dict(kind=str(i["kind"]), goal=str(i["goal"]), quantity=int(i["quantity"]), state=str(i["state"]),
                                   tries=int(i["tries"]), due=str(i["due"]), why=str(i.get("why", ""))) for i in value["orders"]]
            except (OSError, ValueError, KeyError, TypeError):
                self.items = []

    def open(self, kind, goal, quantity):
        """Take up an order. Asking again for the same thing revives it instead of adding another."""
        entry = next((i for i in self.items if (i["kind"], i["goal"]) == (kind, goal)), None)
        if entry is None:
            entry = dict(kind=kind, goal=goal)
            self.items.append(entry)
        if kind in self.queued:
            # The side asked for last is charted first.
            self.items.remove(entry)
            place = next((n for n, i in enumerate(self.items) if i["kind"] == kind), len(self.items))
            self.items.insert(place, entry)
        entry.update(quantity=quantity, state="open", tries=0, due=self.now(), why="")
        self.save()
        return entry

    @staticmethod
    def now(seconds=0):
        return (datetime.now(timezone.utc)+timedelta(seconds=seconds)).isoformat(timespec="seconds")

    def done(self, entry):
        self.items = [i for i in self.items if i is not entry]
        self.save()

    def failed(self, entry, why, wait, most):
        """Try again later, each time after a longer pause. Set aside after too many attempts. Return whether it stays open."""
        entry["tries"] += 1
        entry.update(why=str(why)[:120], due=self.now(wait*entry["tries"]), state="open" if entry["tries"] < most else "aside")
        self.save()
        return entry["state"] == "open"

    def change(self, old, new):
        """Move all orders of one state to another. Return how many there were."""
        found = [i for i in self.items if i["state"] in old]
        for entry in found:
            entry.update(state=new, due=self.now(), tries=0)
        self.save()
        return len(found)

    def drop(self):
        count, self.items = len(self.items), []
        self.save()
        return count

    def next(self):
        """The oldest open order that is due. One charting order waits for the one before it, even while that one rests."""
        now, opened = self.now(), [i for i in self.items if i["state"] == "open"]
        first = {kind: next((i for i in opened if i["kind"] == kind), None) for kind in self.queued}
        return next((i for i in opened if i["due"] <= now and (i["kind"] not in first or i is first[i["kind"]])), None)

    def save(self):
        if self.path:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            draft = self.path.with_suffix(".tmp")
            draft.write_text(json.dumps(dict(version=1, orders=self.items), indent=1) + "\n", encoding="utf-8")
            os.replace(draft, self.path)
