"""The explorers without a body. Each looks after the triangles in one direction and sends the walker along them."""
import json
import os
from math import hypot
from pathlib import Path

from ai_agent_core.choice import rank
from .expedition import triangles, waypoints


class Explorers:
    """Progress of every search. `names` gives the explorer for each direction."""
    def __init__(self, names, rules, path=None):
        self.names, self.rules, self.path = names, rules, path and Path(path)
        self.trips = {d: [t for t in triangles(rules) if t[1] == d] for d in rules["directions"]}
        self.searches = {}
        if self.path:
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
                for what, entry in value["searches"].items():
                    legs = {d: (int(entry["legs"][d][0]), int(entry["legs"][d][1])) for d in self.trips}
                    x, y, z = (int(n) for n in entry["origin"])
                    if value["pattern"] != self.pattern or any(leg < 0 or hop < 0 for leg, hop in legs.values()):
                        raise ValueError("Another search pattern")
                    self.searches[str(what)] = dict(origin=(x, y, z), home=True, legs=legs)
            except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
                self.searches = {}

    @property
    def pattern(self):
        return [self.rules[key] for key in ("local", "step", "rings", "hop", "turns")]

    def begin(self, what, origin, home):
        """Take up a search, from the start when home has moved. Return where its triangles start."""
        entry = self.searches.get(what)
        if entry is None or home and entry["origin"] != origin:
            entry = self.searches[what] = dict(origin=origin, home=home, legs=dict.fromkeys(self.trips, (0, 0)))
        return entry["origin"]

    def points(self, what, trip):
        x, _, z = self.searches[what]["origin"]
        return waypoints((x, z), *trip, self.rules["hop"])

    def next(self, what, here, explored):
        """The best triangle any explorer proposes, as (direction, trip, points, hop), or None when all are done.
        `explored` tells whether a column needs no second look."""
        entry, options = self.searches[what], []
        for order, (direction, trips) in enumerate(self.trips.items()):
            leg, hop = entry["legs"][direction]
            while leg < len(trips):
                points = self.points(what, trips[leg])
                seen = sum(map(explored, points)) / len(points)
                if hop < len(points) and (hop or seen < 1):
                    x, z = points[hop]
                    metrics = dict(started=not hop, size=trips[leg][0], seen=seen, walk=hypot(x-here[0], z-here[2]))
                    options.append((rank(metrics, self.rules["priority"]), order, (direction, trips[leg], points, hop)))
                    break
                leg, hop = leg+1, 0
            entry["legs"][direction] = leg, hop
        self.save()
        return min(options, key=lambda option: option[:2])[2] if options else None

    def reached(self, what, direction, hop):
        """Waypoints before this one need no second visit."""
        legs = self.searches[what]["legs"]
        legs[direction] = legs[direction][0], hop
        self.save()

    def finished(self, what, direction):
        legs = self.searches[what]["legs"]
        legs[direction] = legs[direction][0]+1, 0
        self.save()

    def restart(self, what):
        del self.searches[what]
        self.save()

    def save(self):
        """Only searches around home are worth keeping. Others start wherever he happens to be."""
        if self.path:
            kept = {what: dict(origin=e["origin"], legs=e["legs"]) for what, e in self.searches.items() if e["home"]}
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            draft = self.path.with_suffix(".tmp")
            draft.write_text(json.dumps(dict(version=1, pattern=self.pattern, searches=kept), indent=1) + "\n", encoding="utf-8")
            os.replace(draft, self.path)
