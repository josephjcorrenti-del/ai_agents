"""When own work was last done or failed, and how long to leave it alone."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import state


class Diary:
    """When each idea was last carried out or failed, kept between sessions."""
    def __init__(self, path=None):
        self.path, self.due, self.misses, self.last = path and Path(path), {}, {}, {}
        self.results = {}  # What the last few tries of each job changed.
        self.tried = {}  # When each job was last tried.
        if self.path:
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
                self.due = {str(key): datetime.fromisoformat(when).astimezone(timezone.utc) for key, when in value["due"].items()}
                self.misses = {str(key): int(n) for key, n in value.get("misses", {}).items()}
                self.last = {str(kind): datetime.fromisoformat(when).astimezone(timezone.utc) for kind, when in value.get("last", {}).items()}
                self.results = {str(key): [int(n) for n in past] for key, past in value.get("results", {}).items()}
                self.tried = {str(key): datetime.fromisoformat(when).astimezone(timezone.utc) for key, when in value.get("tried", {}).items()}
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                self.due, self.misses, self.last, self.results, self.tried = {}, {}, {}, {}, {}

    def rests(self, key, now=None):
        return key in self.due and (now or datetime.now(timezone.utc)) < self.due[key]

    def missed(self, key, minutes, now=None):
        """Nothing came of it. Leave it alone, each time twice as long, up to a day."""
        misses = self.misses.get(key, 0)
        self.misses[key] = misses+1
        self.rest(key, min(minutes * 2**min(misses, 10), 1440), now, True)

    def rest(self, key, minutes, now=None, missed=False):
        """Leave an idea alone for a while."""
        if not missed:
            self.misses.pop(key, None)
        self.due[key] = (now or datetime.now(timezone.utc)) + timedelta(minutes=minutes)
        self.save()

    def forget(self, key):
        """Things have changed, so it may be tried again at once. Return whether it was resting."""
        rested = self.rests(key)
        self.due.pop(key, None)
        self.misses.pop(key, None)
        self.save()
        return rested

    def did(self, kind, now=None):
        """This kind of work has had its turn."""
        self.last[kind] = now or datetime.now(timezone.utc)
        self.save()

    def result(self, key, change, most=4, now=None):
        """How much more or less there is after this job."""
        self.results[key] = [*self.results.get(key, ()), change][-most:]
        self.tried[key] = now or datetime.now(timezone.utc)
        self.save()

    def save(self):
        if self.path:
            state.write(self.path, json.dumps(dict(version=1, due={k: v.isoformat(timespec="seconds") for k, v in self.due.items()}, misses=self.misses, tried={k: v.isoformat(timespec="seconds") for k, v in self.tried.items()},
                                         last={k: v.isoformat(timespec="seconds") for k, v in self.last.items()}, results=self.results), indent=1) + "\n")
