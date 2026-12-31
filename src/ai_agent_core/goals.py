"""What an agent wants for itself, beside the daily work. One goal at a time, kept between sessions."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import state


class Goals:
    """The goal of now, how often in a row nothing came of it, and which kinds to leave alone for a while."""
    def __init__(self, path=None):
        self.path, self.now, self.due, self.reached, self.chores = path and Path(path), None, {}, [], None
        if self.path:
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
                now = value["now"] and dict(kind=str(value["now"]["kind"]), since=str(value["now"]["since"]), tries=int(value["now"]["tries"]),
                                            start=dict(value["now"].get("start") or {}))
                due = {str(kind): datetime.fromisoformat(when).astimezone(timezone.utc) for kind, when in value["due"].items()}
                reached = [dict(kind=str(r["kind"]), at=str(r["at"])) for r in value.get("reached", ())]
                chores = value.get("chores")
                self.now, self.due, self.reached, self.chores = now, due, reached, None if chores is None else int(chores)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass

    def rests(self, kind, now=None):
        return kind in self.due and (now or datetime.now(timezone.utc)) < self.due[kind]

    def open(self, kinds):
        """Which of these may be chosen now, in the same order."""
        return [kind for kind in kinds if not self.rests(kind)]

    def turn(self, between):
        """Whether it is time for the goal again, after so much other work."""
        return self.chores is None or self.chores >= between

    def take(self, kind, start=None):
        """Set a goal. `start` is how things stood, to tell later what has changed."""
        self.now = dict(kind=kind, since=datetime.now(timezone.utc).isoformat(timespec="seconds"), tries=0, start=start or {})
        self.save()

    def worked(self, progress):
        """One go at it is over. Return how many in a row have brought nothing."""
        self.chores = 0
        self.now["tries"] = 0 if progress else self.now["tries"]+1
        self.save()
        return self.now["tries"]

    def chore(self):
        self.chores = (self.chores or 0)+1
        self.save()

    def done(self, minutes, most=20):
        self.reached = [*self.reached, dict(kind=self.now["kind"], at=datetime.now(timezone.utc).isoformat(timespec="seconds"))][-most:]
        self.drop(minutes)

    def drop(self, minutes):
        """Let the goal go, and do not choose the same again for so long."""
        kind, self.now = self.now["kind"], None
        self.rest(kind, minutes)

    def rest(self, kind, minutes):
        self.due[kind] = datetime.now(timezone.utc)+timedelta(minutes=minutes)
        self.save()

    def forget(self, key):
        """Things have changed, so it may be tried again at once. Return whether it was resting."""
        rested = self.rests(key)
        self.due.pop(key, None)
        self.save()
        return rested

    def wake(self):
        """Choose anew at once."""
        self.due, self.chores = {}, None
        self.save()

    def save(self):
        if self.path:
            state.write(self.path, json.dumps(dict(version=1, now=self.now, due={k: v.isoformat(timespec="seconds") for k, v in self.due.items()},
                                                   reached=self.reached, chores=self.chores), indent=1) + "\n")
