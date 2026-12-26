"""What is known of a mine, and what to do in it next. Only places that were seen open or dug by the agent are walked on."""
import heapq
import json
import os
from math import dist
from pathlib import Path

WAYS = {"north": (0, -1), "east": (1, 0), "south": (0, 1), "west": (-1, 0)}
SEEN = 24  # Beyond this many steps in one go he looks around again.
GLOW = 14  # How far the adapter notices torches, in blocks.
PORCH = 8  # Steps under the open sky that still belong to the mine.
CAVE = 3   # What an open place costs per way out beyond two. Stairs and tunnels are narrow, caves are not.


class Mining:
    """One trip down and back. Remembers how far it got across danger and calls."""
    def __init__(self, goal=None):
        self.goal = goal                # What we are short of, or None until the planner has looked.
        self.fitted = self.told = self.started = False
        self.phase = "down"             # down, up or home.
        self.why = ""
        self.fights = 0                 # Won so far.
        self.dug = 0                    # Blocks of tunnel on this trip.
        self.before = None              # What he carried at the start.
        self.entry, self.finished, self.trouble = None, False, ""


class Mine:
    """The open places of one mine, the ore seen from them and the tunnels dug so far. Kept between sessions."""
    def __init__(self, path=None):
        self.path = path and Path(path)
        self.clear(None)
        if self.path:
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
                self.entrance = tuple(value["entrance"])
                self.places = {tuple(p) for p in value["places"]}
                self.ores = {tuple(at): str(name) for at, name in value["ores"]}
                self.refused = {tuple(at): str(why) for at, why in value["refused"]}
                self.tunnels = [dict(start=tuple(t["start"]), direction=str(t["direction"]), length=int(t["length"]), why=str(t["why"]))
                                for t in value["tunnels"] if t["direction"] in WAYS]
                self.spawners = {tuple(p) for p in value["spawners"]}
                self.sky = {tuple(p) for p in value["sky"]}
                self.lights = {tuple(p) for p in value.get("lights", ())}
                self.toured, self.trips = bool(value["toured"]), int(value["trips"])
            except (OSError, ValueError, KeyError, TypeError):
                self.clear(None)

    def clear(self, entrance):
        self.entrance = entrance
        self.places, self.ores, self.refused, self.tunnels, self.spawners = set(), {}, {}, [], set()
        self.toured, self.trips = False, 0
        self.sky = set()  # Places without a roof.
        self.lights = set()
        self.shut, self.doubts = set(), set()  # Steps that were refused on this trip, and those that failed once.

    def begin(self, entrance):
        """Start a trip. Another entrance is another mine."""
        if self.entrance is None or dist(self.entrance, entrance) > 8:
            self.clear(tuple(entrance))
        self.shut.clear()
        self.doubts.clear()

    def save(self):
        if not self.path:
            return
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        draft = self.path.with_suffix(".tmp")
        draft.write_text(json.dumps(dict(version=1, entrance=self.entrance, toured=self.toured, trips=self.trips, places=sorted(self.places), sky=sorted(self.sky), lights=sorted(self.lights),
                                         ores=sorted(self.ores.items()), refused=sorted(self.refused.items()), tunnels=self.tunnels,
                                         spawners=sorted(self.spawners))) + "\n", encoding="utf-8")
        os.replace(draft, self.path)

    def take(self, view, here):
        """Add what he sees from here. Ore that should be in view close by and is not has gone."""
        sky = {tuple(p) for p in view["sky"]}
        # Outside, only the first steps belong to the mine.
        self.places |= {p for p in map(tuple, view["places"]) if p not in sky or self.entrance and dist(p, self.entrance) <= PORCH}
        self.sky = (self.sky - {tuple(p) for p in view["places"]}) | sky & self.places
        self.spawners |= {tuple(p) for p in view["spawners"]}
        self.lights = {a for a in self.lights if max(abs(p-q) for p, q in zip(a, here)) > GLOW} | {tuple(p) for p in view["lights"]}
        shown = {tuple(o["at"]): o["name"] for o in view["ores"]}
        for at in [a for a in self.ores if dist(a, here) <= 2.5 and a not in shown]:
            del self.ores[at]
        self.ores |= shown
        # With a better pickaxe it is worth another look.
        hard = {tuple(o["at"]) for o in view["ores"] if o["hard"]}
        for at in shown:
            if at in hard:
                self.refused[at] = "hard"
            elif self.refused.get(at) == "hard":
                del self.refused[at]

    def doubt(self, place, step, failure):
        """A step that did not work. In the way is in the way. Anything else, except a blow or a call, may happen once."""
        if failure in ("interrupted", "health-dropped", "server-correction", "start-mismatch"):
            return
        if failure in ("terrain-obstruction", "unsafe-ledge") or (place, step) in self.doubts:
            self.shut.add((place, step))
        self.doubts.add((place, step))

    def beside(self, position, within=2):
        """The known place nearest to a position, or None."""
        near = min(self.places, key=lambda p: dist(p, position), default=None)
        return near if near and dist(near, position) <= within else None

    def inside(self, position):
        """Whether someone there is below the first steps, with rock overhead."""
        return self.entrance is not None and position[1] <= self.entrance[1]-3 and self.beside(position) not in (None, *self.sky)

    def around(self, place):
        x, y, z = place
        return [q for dx, dz in WAYS.values() for q in ((x+dx, y, z+dz), (x+dx, y+1, z+dz), (x+dx, y-1, z+dz))
                if q in self.places and (place, q) not in self.shut]

    def lit(self, place, reach):
        """Whether a torch is close enough along the way to keep monsters from appearing. One behind rock gives no light here."""
        lights = {(x, y-h, z) for x, y, z in self.lights for h in range(4)}
        seen, ring = {place}, [place]
        for _ in range(reach+1):
            if lights & set(ring):
                return True
            ring = list({q for p in ring for q in self.around(p)} - seen)
            seen |= set(ring)
        return False

    def costs(self, start):
        """What it takes to get everywhere from here. Open caves count for more than stairs and tunnels."""
        cost, parent, queue = {start: 0}, {start: None}, [(0, start)]
        while queue:
            spent, place = heapq.heappop(queue)
            if spent > cost[place]:
                continue
            for side in self.around(place):
                total = spent + 1 + CAVE*max(0, len(self.around(side))-2)
                if total < cost.get(side, float("inf")):
                    cost[side], parent[side] = total, place
                    heapq.heappush(queue, (total, side))
        return cost, parent

    @staticmethod
    def trace(parent, goal):
        path = []
        while goal:
            path.append(goal)
            goal = parent[goal]
        return path[::-1]

    def way(self, start, goal):
        cost, parent = self.costs(start)
        return self.trace(parent, goal) if goal in cost else None

    def spine(self):
        """The main way down: from the entrance to the deepest place that is worth its way."""
        start = self.beside(self.entrance, 6)
        if start is None:
            return []
        cost, parent = self.costs(start)
        return self.trace(parent, max(cost, key=lambda p: (start[1]-p[1] - .2*cost[p], p)))

    def quiet(self, place, keep_off):
        return all(dist(place, s) > keep_off for s in self.spawners)

    def ore(self, here, rules):
        """The next ore to dig: (ore, place to stand, cells to dig on the way there, path), or None."""
        cost, parent = self.costs(here)
        found = []
        for at, name in self.ores.items():
            if at in self.refused or not self.quiet(at, rules["keep_off"]):
                continue
            x, y, z = at
            stands = [(x, y-2, z)] + [(x+dx, y-h, z+dz) for dx, dz in WAYS.values() for h in (0, 1, 2)]
            for stand in stands:
                if stand in cost:
                    found.append((cost[stand], at, stand, []))
                    continue
                for dx, dz in WAYS.values():
                    for n in range(1, rules["detour"]+1):
                        base = stand[0]-dx*n, stand[1], stand[2]-dz*n
                        if base in cost:
                            cells = [(base[0]+dx*i, base[1], base[2]+dz*i) for i in range(1, n+1)]
                            if at not in cells:
                                found.append((cost[base]+4*n, at, base, cells))
                            break
        if not found:
            return None
        _, at, stand, cells = min(found, key=lambda f: (f[0], len(f[3]), f[1], f[2]))
        return at, stand, cells, self.trace(parent, stand)

    def beside_ores(self, here):
        """Every ore within arm's reach of this place."""
        x, y, z = here
        close = {(x, y+2, z), (x, y+3, z)} | {(x+dx, y+h, z+dz) for dx, dz in WAYS.values() for h in (0, 1, 2)}
        return [at for at in sorted(close & set(self.ores)) if at not in self.refused]

    @staticmethod
    def head(tunnel):
        dx, dz = WAYS[tunnel["direction"]]
        x, y, z = tunnel["start"]
        return x+dx*tunnel["length"], y, z+dz*tunnel["length"]

    def tunnel(self, depth, rules):
        """The tunnel to go on with, or a new one off the main way down at about this height. None when there is no room."""
        opened = [t for t in self.tunnels if not t["why"] and self.head(t) in self.places]
        if opened:
            return min(opened, key=lambda t: abs(t["start"][1]-depth))
        spine, found = self.spine(), []
        for i, place in enumerate(spine):
            # There has to be some ground overhead, and room beside the steps.
            if place[1] > self.entrance[1]-rules["cover"] or not self.quiet(place, rules["keep_off"]):
                continue
            if {place, (place[0], place[1]+1, place[2])} & self.lights:
                continue  # Digging here would take the wall away behind the torch.
            for n, (direction, (dx, dz)) in enumerate(WAYS.items()):
                along = [q for q in spine[max(0, i-1):i+2] if q != place]
                if any((q[0]-place[0])*dx + (q[2]-place[2])*dz for q in along):
                    continue  # That is the way the stairs go.
                if any((place[0]+dx, place[1]+h, place[2]+dz) in self.places for h in (-1, 0, 1)):
                    continue
                if any(t["direction"] == direction and dist(t["start"], place) < rules["apart"]*1.4 and abs(t["start"][1]-place[1]) < rules["apart"] for t in self.tunnels):
                    continue
                found.append((abs(place[1]-depth), sum(t["direction"] == direction for t in self.tunnels), n, place, direction))
        if not found:
            return None
        *_, place, direction = min(found)
        tunnel = dict(start=place, direction=direction, length=0, why="")
        self.tunnels.append(tunnel)
        return tunnel

    def cells(self, tunnel, rules, most):
        """The next blocks of ground to clear."""
        dx, dz = WAYS[tunnel["direction"]]
        x, y, z = self.head(tunnel)
        return [(x+dx*i, y, z+dz*i) for i in range(1, min(most, rules["length"]-tunnel["length"])+1)]


def shortage(stock, rules):
    """What there is least of, compared with what we want to have. The one listed first wins a tie."""
    return min(rules["wants"], key=lambda name: stock.get(name, 0)/rules["wants"][name])
