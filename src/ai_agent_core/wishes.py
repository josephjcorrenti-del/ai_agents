"""Things an agent was asked for and cannot make yet. They stay in mind until what is missing turns up."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import state


class Wishes:
    def __init__(self, path=None, most=8):
        self.path, self.most, self.items, self.closed = path and Path(path), most, [], []
        if self.path:
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
                self.items = [dict(goal=str(i["goal"]), quantity=int(i["quantity"]), lacks={str(k): int(n) for k, n in i["lacks"].items()}, since=str(i["since"]))
                              for i in value["wishes"]]
                self.closed = [dict(skill=str(c["skill"]), at=c["at"] and [float(n) for n in c["at"]], until=str(c["until"])) for c in value.get("closed", ())]
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                self.items, self.closed = [], []

    def want(self, goal, quantity, lacks):
        """Keep this in mind. Asked again it is the same wish. The oldest goes when there are too many."""
        since = next((i["since"] for i in self.items if i["goal"] == goal), None) or datetime.now(timezone.utc).isoformat(timespec="seconds")
        entry = dict(goal=goal, quantity=quantity, lacks=dict(lacks), since=since)
        self.items = [*(i for i in self.items if i["goal"] != goal), entry][-self.most:]
        self.save()
        return entry

    def got(self, goal):
        """It is there, or nobody wants it any more. Return whether it was wished for."""
        before = len(self.items)
        self.items = [i for i in self.items if i["goal"] != goal]
        if len(self.items) < before:
            self.save()
        return len(self.items) < before

    def bar(self, skill, at, hours=24):
        """This did not work, there or anywhere. For a day he looks for another way."""
        until = datetime.now(timezone.utc)+timedelta(hours=hours)
        self.closed = [*self.closed, dict(skill=skill, at=at and list(at), until=until.isoformat(timespec="seconds"))][-64:]
        self.save()

    def barred(self, now=None):
        now = now or datetime.now(timezone.utc)
        return [(c["skill"], c["at"] and tuple(c["at"])) for c in self.closed if datetime.fromisoformat(c["until"]) > now]

    def drop(self):
        count, self.items, self.closed = len(self.items), [], []
        if count:
            self.save()
        return count

    def save(self):
        if self.path:
            state.write(self.path, json.dumps(dict(version=1, wishes=self.items, closed=self.closed), indent=1) + "\n")
