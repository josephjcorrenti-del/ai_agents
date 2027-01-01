"""What is known of a mine, and what to do in it next. Only places that were seen open or dug by the agent are walked on."""
import heapq
import json
from collections import Counter
from copy import deepcopy
from math import ceil, dist
from pathlib import Path

from ai_agent_core import state
from .bases import WAYS, MiningRoom, family

GLOW = 14  # How far the adapter notices torches, in blocks.
PORCH = 8  # Steps under the open sky that still belong to the mine.
ENOUGH = "it is long enough"
CAVERNS = "caverns"  # What a trip is for that looks for caves instead of ore of one kind.
ASIDE = 3  # So far from his own ways he has seen everything.
AGAIN = {"no way there", "hidden", "refused", "unknown", "floor"}  # Reasons that another trip may find gone.
WIDE = 12  # So many open places around one, counting its own, make it part of a cave. A tunnel has 5, a crossing 9.
HOLLOW = 30  # So many of them together are a cave. Fewer are a hole he dug himself.
LOOK = 20  # So far away he notices where he can walk.
CROWD = 5  # The same when there is more to see than he takes in at once.
CAVE = 3   # What an open place costs per way out beyond two. Stairs and tunnels are narrow, caves are not.


class Mining:
    """One trip down and back. Remembers how far it got across danger and calls."""
    def __init__(self, goal=None, quota=None):
        self.quota, self.found = quota, {}  # How much of the goal was ordered, or None for a full trip. What he brought home.
        self.goal = goal                # What we are short of, or None until the planner has looked.
        self.fitted = self.told = self.started = self.renewed = False
        self.phase = "down"             # down, up or home.
        self.why = ""
        self.fights = 0                 # Won so far.
        self.rested = 0                 # Seconds he has waited to get well.
        self.build = False              # Whether he carries what a room needs.
        self.visit, self.walks = None, 0  # Why he is on the way to the room, and how many tries that took.
        self.done = set()               # Reasons for a visit that need no other one on this trip.
        self.dug = 0                    # Blocks of tunnel on this trip.
        self.before = None              # What he carried at the start.
        self.haul = False               # Whether he only fetches what lies in the room.
        self.entry, self.finished, self.trouble = None, False, ""
        self.spared = None              # On a trip to the caverns: ore beside caves that he may take now.
        self.smelting = {}              # Ore of this trip that is still in the furnace down there.
        self.aim = None                 # The part of a cavern he is on his way to.


def vein(at):
    """The part of the mine an ore lies in, as a name. Two at work do not go for ore in the same one."""
    return "_".join(str(n//8) for n in at)


class Mine:
    """The open places of one mine, the ore seen from them and the tunnels dug so far. Kept between sessions."""
    def __init__(self, path=None):
        self.path = path and Path(path)
        self.read = self.stamp()
        self.clear(None)
        if self.path:
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
                self.entrance = tuple(value["entrance"])
                self.places = {tuple(p) for p in value["places"]}
                self.ores = {tuple(at): str(name) for at, name in value["ores"]}
                self.refused = {tuple(at): str(why) for at, why in value["refused"]}
                self.tries = {tuple(at): int(n) for at, n in value.get("tries", ())}
                self.tunnels = [dict(start=tuple(t["start"]), direction=str(t["direction"]), length=int(t["length"]), why=str(t["why"]),
                                     **({"limit": int(t["limit"])} if "limit" in t else {}))
                                for t in value["tunnels"] if t["direction"] in WAYS]
                self.stairs = [dict(start=tuple(t["start"]), direction=str(t["direction"]), length=int(t["length"]), why=str(t["why"]), limit=int(t["limit"]))
                               for t in value.get("stairs", ()) if t["direction"] in WAYS]
                self.spawners = {tuple(p) for p in value["spawners"]}
                self.lit = {tuple(p) for p in value.get("lit", ())}
                self.driven = {tuple(at): int(n) for at, n in value.get("driven", ())}
                self.barred = {(tuple(p), tuple(q)) for p, q in value.get("barred", ())}
                self.stops = {(tuple(p), tuple(q)) for p, q in value.get("stops", ())}
                self.sky = {tuple(p) for p in value["sky"]}
                self.lights = {tuple(p) for p in value.get("lights", ())}
                self.toured, self.trips = bool(value["toured"]), int(value["trips"])
                self.unseen = {tuple(p) for p in value["unseen"]} if "unseen" in value else None
                self.nooks = [(tuple(at), str(way)) for at, way in value.get("nooks", ())]
                if room := value.get("room"):
                    self.room = MiningRoom.restore("mining room", room)  # Raises when it makes no sense.
                if self.unseen is None:
                    # A map from before he noted this. Close to his own ways he has seen everything.
                    ways = self.walked()
                    self.unseen = {p for p in self.places-ways if all(dist(p, q) > ASIDE for q in ways)}
                if value.get("version", 1) < 3:
                    # He did not know how to aim at ore from below then.
                    self.refused = {at: why for at, why in self.refused.items() if why != "hidden"}
                if value.get("version", 1) == 1:
                    # He could not dig through gravel then. These tunnels get another try.
                    for tunnel in self.tunnels:
                        if tunnel["why"] in ("falls", "floor", "strange"):
                            tunnel["why"] = ""
            except (OSError, ValueError, KeyError, TypeError):
                self.clear(None)
        self.base = self.snapshot()  # What the file said when he last read or wrote it.

    def clear(self, entrance):
        self.entrance = entrance
        self.places, self.ores, self.refused, self.tunnels, self.spawners = set(), {}, {}, [], set()
        self.toured, self.trips = False, 0
        self.sky = set()  # Places without a roof.
        self.driven = {}  # Where monsters drove him out of a cave, and how often.
        self.barred = set()  # Steps up that nobody can climb, for example under a low ceiling: (lower, upper).
        self.stops, self.fresh = set(), set()  # Where he closed the main way down behind him: (stand, closed place), and those of this trip.
        self.lit = set()  # Spawners with so much light around them that nothing comes out.
        self.sealed = set()  # What he closed on this trip. It stays closed until the next.
        self.lights = set()
        self.main = None, []  # The main way down, and what it was worked out from.
        self.hollow = None, set(), []  # The same for natural caves.
        self.stairs = []  # Ways he dug further down, like tunnels.
        self.unseen = set()  # Places he could walk to, but has not seen from close by.
        self.room, self.nooks = None, []  # The room he made, and places where none could be.
        self.tries, self.reviewed = {}, None  # How often he gave up on an ore, and the trip on which he went over them.
        self.blind = {}  # Ore he could not reach, and where he stood then. Forgotten between sessions.
        self.again = set()  # Ore that got a second chance on this trip.
        self.wary = set()  # Where he ran from a monster on this trip. He goes elsewhere.
        self.shut, self.doubts = set(), set()  # Steps that were refused on this trip, and those that failed once.

    def begin(self, entrance, tries=1):
        """Start a trip. Another entrance is another mine. Ore he gave up on is tried on so many trips in all."""
        if self.entrance is None or dist(self.entrance, entrance) > 8:
            self.clear(tuple(entrance))
        self.shut.clear()
        self.fresh.clear()
        self.sealed.clear()
        self.doubts.clear()
        self.again.clear()
        if self.reviewed != self.trips:
            # A new trip: ore he gave up on gets another chance, but not for ever.
            self.reviewed = self.trips
            for at in [at for at, why in self.refused.items() if why in AGAIN and self.tries.get(at, 1) < tries]:
                del self.refused[at]
                self.blind.pop(at, None)
            for tunnel in self.tunnels:
                if tunnel["why"] == "refused":  # Something went wrong there. The rock may be fine.
                    tunnel["why"] = ""

    def refuse(self, at, why):
        """Leave this ore for now."""
        self.refused[at] = why
        self.tries[at] = self.tries.get(at, 0)+1

    def too_hard(self):
        """Whether there is ore he knows and could not break."""
        return any(why == "hard" and at in self.ores for at, why in self.refused.items())

    def stamp(self):
        try:
            return ((found := self.path.stat()).st_mtime_ns, found.st_ino) if self.path else None
        except OSError:
            return None

    def snapshot(self):
        """What is shared with other agents, in a form that can be compared and joined."""
        return deepcopy(dict(entrance=self.entrance, trips=self.trips, places=self.places, barred=self.barred, stops=self.stops, driven=self.driven, sky=self.sky, lights=self.lights, spawners=self.spawners, lit=self.lit, nooks=set(self.nooks),
                             ores=self.ores, refused=self.refused, tries=self.tries, tunnels={(t["start"], t["direction"]): t for t in self.tunnels},
                             stairs={(t["start"], t["direction"]): t for t in self.stairs}, unseen=self.unseen,
                             room=dict(room=self.room.record()) if self.room else {}, toured=self.toured))

    def join(self, theirs):
        """Add what another agent has written since he last read the file."""
        base, ours, other = self.base, self.snapshot(), theirs.snapshot()
        if not base["entrance"] == ours["entrance"] == other["entrance"]:
            return  # Another mine. What he knows now replaces it.
        both = {key: state.merged(base[key], ours[key], other[key]) for key in
                ("places", "barred", "stops", "driven", "sky", "lights", "spawners", "lit", "nooks", "ores", "refused", "tries", "tunnels", "stairs", "unseen", "room")}
        # Each knows best what is too hard for the pickaxe he carries.
        for at in base["ores"].keys() & ours["ores"].keys():
            if ours["refused"].get(at) == "hard":
                both["refused"][at] = "hard"
            elif both["refused"].get(at) == "hard":
                del both["refused"][at]
        for key in ("places", "barred", "stops", "driven", "sky", "lights", "spawners", "lit", "ores", "refused", "tries", "unseen"):
            setattr(self, key, both[key])
        self.nooks, self.tunnels = sorted(both["nooks"]), list(both["tunnels"].values())
        self.stairs = list(both["stairs"].values())
        self.room = MiningRoom.restore("mining room", both["room"]["room"]) if both["room"] else None
        self.toured, self.trips = ours["toured"] or other["toured"], other["trips"]+ours["trips"]-base["trips"]

    def refresh(self):
        """Read what another agent has added since. Only for one who is not at work in there."""
        if self.stamp() != self.read:
            self.__init__(self.path)

    def save(self):
        """Join what he knows with what others have written meanwhile, and write it down."""
        if not self.path:
            return
        with state.locked(self.path):
            if self.stamp() != self.read:
                self.join(Mine(self.path))
            self.write()
        self.base = self.snapshot()

    def write(self):
        state.write(self.path, json.dumps(dict(version=3, entrance=self.entrance, toured=self.toured, trips=self.trips, places=sorted(self.places), barred=sorted(self.barred), stops=sorted(self.stops), driven=sorted(self.driven.items()), sky=sorted(self.sky), room=self.room and self.room.record(), nooks=self.nooks, lights=sorted(self.lights),
                                         ores=sorted(self.ores.items()), refused=sorted(self.refused.items()), tries=sorted(self.tries.items()), tunnels=self.tunnels, stairs=self.stairs, unseen=sorted(self.unseen),
                                         spawners=sorted(self.spawners), lit=sorted(self.lit))) + "\n")
        self.read = self.stamp()

    def take(self, view, here):
        """Add what he sees from here. Ore close by that is not there any more has gone. In a corner it may only be out of sight."""
        sky, hidden = {tuple(p) for p in view["sky"]}, {tuple(p) for p in view.get("unseen", ())}-{tuple(here)}
        # What he has seen once stays seen, also from behind a corner.
        self.unseen = self.unseen-({tuple(p) for p in view["places"]}-hidden) | hidden-self.places
        # From the other side, in the cave, ore he left because of it may be in reach.
        fresh = [p for p in map(tuple, view["places"]) if p not in self.places]
        for at in [at for at, why in self.refused.items() if why == "cave" and at not in self.again and any(dist(at, p) <= 2.5 for p in fresh)]:
            self.again.add(at)
            del self.refused[at]
            self.blind.pop(at, None)
        if "barred" in view:
            self.mend({tuple(p) for p in view["places"]}, {(tuple(p), tuple(q)) for p, q in view["barred"]}, here, LOOK if view["whole"] else CROWD)
        # Outside, only the first steps belong to the mine.
        self.places |= {p for p in map(tuple, view["places"]) if p not in sky or self.entrance and dist(p, self.entrance) <= PORCH}
        self.unseen &= self.places
        self.sky = (self.sky - {tuple(p) for p in view["places"]}) | sky & self.places
        shown = {tuple(p) for p in view["spawners"]}
        if "judge" in view:
            # What he can tell from here: which are gone, and which are lit.
            close = {p for p in self.spawners | shown if dist(p, here) <= view["judge"]-1}
            self.spawners -= close-shown
            self.lit = self.lit-close | {tuple(p) for p in view["lit"]}
        self.spawners |= shown
        self.lit &= self.spawners
        self.lights = {a for a in self.lights if max(abs(p-q) for p, q in zip(a, here)) > GLOW} | {tuple(p) for p in view["lights"]}
        shown = {tuple(o["at"]): o["name"] for o in view["ores"]}
        near = {tuple(p) for p in view.get("near", ())}
        for at in [a for a in self.ores if dist(a, here) <= 2.5 and a not in shown and a not in near]:
            del self.ores[at]
        self.ores |= shown
        # With a better pickaxe it is worth another look.
        hard = {tuple(o["at"]) for o in view["ores"] if o["hard"]}
        for at in shown:
            if at in hard:
                self.refused[at] = "hard"
            elif self.refused.get(at) == "hard":
                del self.refused[at]
        # The same goes for ore he only remembers, and for tunnels that ended at it.
        ripe = {at for at, name in self.ores.items() if name in view.get("breaks", ()) and at not in hard}
        for at in ripe:
            if self.refused.get(at) == "hard":
                del self.refused[at]
        for tunnel in self.tunnels:
            if tunnel["why"] == "hard":
                (x, y, z), (dx, dz) = self.head(tunnel), WAYS[tunnel["direction"]]
                if ripe & {(x+dx, y, z+dz), (x+dx, y+1, z+dz)}:
                    tunnel["why"] = ""

    def look(self, view):
        """Take what he sees from here as all there is, also what lies outside."""
        self.places = {tuple(p) for p in view["places"]}
        self.barred = {(tuple(p), tuple(q)) for p, q in view.get("barred", ())}

    def mend(self, seen, barred, here, far):
        """Forget places that are not there any more, and learn which steps cannot be climbed. He sees all places up to `far` that he can walk to."""
        for x, y, z in seen:
            # Where he can stand here, there is no ground for him a block higher or lower.
            self.places -= {(x, y+1, z), (x, y-1, z)}-seen
            for dx, dz in WAYS.values():
                p = x+dx, y, z+dz
                # Nothing keeps him from the block beside him but a wall, or a hole in the floor.
                if p in self.places and p not in seen and max(abs(a-b) for a, b in zip(p, here)) < far:
                    self.places.discard(p)
        self.barred = {(p, q) for p, q in self.barred if p in self.places and q in self.places and not (p in seen and q in seen)} | barred

    def walked(self):
        """Where he must have been: on the main way down, in his tunnels, and wherever a torch hangs."""
        ways = {self.head(dict(t, length=n)) for t in self.tunnels for n in range(t["length"]+1)} | set(self.spine())
        near = {(x+dx, y-h, z+dz) for x, y, z in self.lights for dx, dz in ((0, 0), *WAYS.values()) for h in (0, 1)}
        return (ways | near) & self.places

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
                if q in self.places and (place, q) not in self.shut and (place, q) not in self.barred and (q, place) not in self.barred]

    def costs(self, start, shun=(), cave=CAVE):
        """What it takes to get everywhere from here. Open caves count for more than stairs and tunnels, unless `cave` is 0. He keeps out of what he has to `shun`."""
        cost, parent, queue = {start: 0}, {start: None}, [(0, start)]
        while queue:
            spent, place = heapq.heappop(queue)
            if spent > cost[place]:
                continue
            for side in self.around(place):
                if side in shun:
                    continue
                total = spent + 1 + cave*max(0, len(self.around(side))-2)
                if total < cost.get(side, float("inf")):
                    cost[side], parent[side] = total, place
                    heapq.heappush(queue, (total, side))
        return cost, parent

    def gaps(self, here, top):
        """Where one block would join the ways from here with those from the top, as on stairs with a step gone. Return pairs of where to stand and the hole, nearest first."""
        below, above = self.costs(here)[0], self.costs(top)[0]
        found = []
        for x, y, z in below:
            for dx, dz in WAYS.values():
                a, b = x+dx, z+dz
                if (a, y+1, b) not in below and any(p in above for p in ((a, y+1, b), *((a+i, y+1+h, b+k) for i, k in WAYS.values() for h in (-1, 0, 1)))):
                    found.append(((x, y, z), (a, y, b)))
        return sorted(found, key=lambda pair: below[pair[0]])

    @staticmethod
    def trace(parent, goal):
        path = []
        while goal:
            path.append(goal)
            goal = parent[goal]
        return path[::-1]

    def way(self, start, goal, shun=()):
        cost, parent = self.costs(start, shun)
        return self.trace(parent, goal) if goal in cost else None

    def spine(self):
        """The main way down: from the entrance to the deepest place that is worth its way."""
        now = self.entrance, hash(frozenset(self.places)), len(self.shut), hash(frozenset(self.barred))
        if self.main[0] != now:
            self.main = now, self.descend()
        return list(self.main[1])

    def descend(self):
        start = self.beside(self.entrance, 6)
        if start is None:
            return []
        cost, parent = self.costs(start)
        return self.trace(parent, max(cost, key=lambda p: (start[1]-p[1] - .2*cost[p], p)))

    def quiet(self, place, rules, more=0):
        return all(dist(place, s) > rules["keep_off"]+more for s in self.spawners-self.lit) and all(dist(place, w) > rules["wary"] for w in self.wary)

    def floors(self, at):
        """Whether this ore is part of a floor he walks on."""
        return (at[0], at[1]+1, at[2]) in self.places

    def ore(self, here, rules, filler=False, goal=None, spared=(), others=()):
        """The next ore to dig: (ore, place to stand, cells to dig on the way there, path), or None.
        Ore in a floor is dug from beside it, or from the step below, and only with `filler` to close the hole.
        What he came for, the `goal`, is worth a longer way, and so is what was `spared`. Where `others` are going he does not go.
        Caves are only for trips to the caverns: there are monsters, and he has to be ready for them."""
        cost, parent = self.costs(here, *((self.shunned(rules), 0) if goal == CAVERNS else (self.caves(),)))
        found = []
        for at, name in self.ores.items():
            if vein(at) in others or at in self.refused or not self.quiet(at, rules) or goal == CAVERNS and not self.shallow(at, rules):
                continue
            x, y, z = at
            top = x, y+1, z
            if self.floors(at):
                if filler:
                    found += [(cost[stand]+2, at, stand, []) for dx, dz in WAYS.values() for stand in ((x+dx, y+1, z+dz), (x+dx, y, z+dz))
                              if stand in cost and stand not in self.blind.get(at, ())]
                continue
            if filler and top not in self.ores:
                # Beside a floor. First he digs his way on top of it.
                for dx, dz in WAYS.values():
                    n = next((n for n in range(1, rules["detour"]+1) if (x-dx*n, y+1, z-dz*n) in cost), None)
                    if n and (base := (x-dx*n, y+1, z-dz*n)) not in self.blind.get(at, ()):
                        found.append((cost[base]+4*n+2, at, base, [(base[0]+dx*i, y+1, base[2]+dz*i) for i in range(1, n+1)]))
            stands = [(x, y-2, z)] + [(x+dx, y-h, z+dz) for dx, dz in WAYS.values() for h in (0, 1, 2)]
            for stand in stands:
                if stand in self.blind.get(at, ()):
                    continue
                if stand in cost:
                    found.append((cost[stand], at, stand, []))
                    continue
                for dx, dz in WAYS.values():
                    for n in range(1, rules["detour"]+1):
                        base = stand[0]-dx*n, stand[1], stand[2]-dz*n
                        if base in cost:
                            cells = [(base[0]+dx*i, base[1], base[2]+dz*i) for i in range(1, n+1)]
                            # Over a hole there is nothing to stand on.
                            open_below = any((a, b-h, c) in self.places for a, b, c in cells for h in (1, 2))
                            if at not in cells and not open_below and not self.sealed & set(cells):
                                found.append((cost[base]+4*n, at, base, cells))
                            break
        if not found:
            return None
        wanted = goal.removeprefix("raw_")+"_ore" if goal else ""
        if goal:
            # Other common ore only when it is not far. Rare ore is worth the stairs.
            caves = self.caves()-self.closed(rules) if goal == CAVERNS else ()
            common = tuple(name.removeprefix("raw_")+"_ore" for name in rules["wants"] if name not in rules["precious"])
            found = [f for f in found if f[1] in spared or self.ores[f[1]].endswith(wanted) or f[0] <= rules["aside"] or any(dist(f[1], p) <= rules["beside"] for p in caves) or not self.ores[f[1]].endswith(common)]
            if not found:
                return None
        _, at, stand, cells = min(found, key=lambda f: (f[0] + rules["farther"]*(not self.ores[f[1]].endswith(wanted)), len(f[3]), f[1], f[2]))
        return at, stand, cells, self.trace(parent, stand)

    def miss(self, at, here, why):
        """This ore did not come loose from here. Out of sight is not out of reach, so he may try from two more places."""
        spots = self.blind.setdefault(at, set())
        spots.add(here)
        if why != "hidden" or len(spots) >= 3:
            self.refuse(at, why)

    def beside_ores(self, here, filler=False):
        """Every ore within arm's reach of this place."""
        x, y, z = here
        close = {(x, y+2, z), (x, y+3, z)} | {(x+dx, y+h, z+dz) for dx, dz in WAYS.values() for h in (0, 1, 2)}
        steps = {(x+dx, y+h, z+dz) for dx, dz in WAYS.values() for h in (-1, 0)} if filler else set()
        return [at for at in sorted((close | steps) & set(self.ores)) if at in (steps if self.floors(at) else close)
                and at not in self.refused and here not in self.blind.get(at, ())]

    @staticmethod
    def head(tunnel, down=0):
        """The end of a tunnel, or of stairs that go `down` one block at every step."""
        dx, dz = WAYS[tunnel["direction"]]
        x, y, z = tunnel["start"]
        return x+dx*tunnel["length"], y-down*tunnel["length"], z+dz*tunnel["length"]

    def deepen(self, depth, rules, begin=True):
        """The stairs to go on with, or new ones from the end of the main way down, until it reaches this height. None when it has, or when there is no way."""
        spine = self.spine()
        if not spine or spine[-1][1] <= depth:
            return None
        for stairs in self.stairs:
            if not stairs["why"] and stairs["length"] < stairs["limit"] and self.head(stairs, 1) in self.places:
                return stairs
        if sum(s["why"] not in ("", ENOUGH) for s in self.stairs) >= rules["stairs"]:
            return None
        for i in range(len(spine)-1, max(0, len(spine)-rules["turns"]), -1):
            place, before = spine[i], spine[i-1]
            ahead = place[0]-before[0], place[2]-before[2]
            for direction in sorted(WAYS, key=lambda way: WAYS[way] != ahead):
                if any(s["start"] == place and s["direction"] == direction for s in self.stairs):
                    continue
                if (room := self.descent(place, direction, place[1]-depth, rules)) >= min(rules["apart"], place[1]-depth):
                    stairs = dict(start=place, direction=direction, length=0, why="", limit=room)
                    if begin:
                        self.stairs.append(stairs)
                    return stairs
        return None

    def descent(self, start, direction, most, rules):
        """How many steps down he can dig from here before he comes close to another open place."""
        (x, y, z), (dx, dz) = start, WAYS[direction]
        used = self.places | ({at for _, at in self.room.placed} if self.room else set())
        for i in range(1, most+1):
            a, b, c = x+dx*i, y-i, z+dz*i
            if not self.quiet((a, b, c), rules):
                return i-1
            if any((a-dz*side, b+up, c+dx*side) in used for side in (-1, 0, 1) for up in range(-2, 4)):
                return max(0, i-2)
        return most

    def shunned(self, rules):
        """Open places near a spawner. The main way down leads past, but nobody has to go there."""
        return ({p for p in self.places if not self.quiet(p, rules)} | self.closed(rules))-set(self.spine())

    def caves(self):
        """The open places of natural caves. His stairs and tunnels do not count, also where they lead through one."""
        now = frozenset(self.places), len(self.tunnels), sum(t["length"] for t in self.tunnels), len(self.shut), hash(frozenset(self.barred))
        if self.hollow[0] != now:
            dug = {self.head(dict(t, length=n)) for t in self.tunnels for n in range(t["length"]+1)} | set(self.spine())
            dug |= {self.head(dict(t, length=n), 1) for t in self.stairs for n in range(t["length"]+1)}
            left = {p for p in self.places-dug-self.sky if self.wide(p)}
            found, parts = set(), []
            while left:
                part = todo = {left.pop()}
                while todo:
                    todo = {(x+a, y+h, z+b) for x, y, z in todo for a in (-1, 0, 1) for b in (-1, 0, 1) for h in (-1, 0, 1)} & left
                    left -= todo
                    part = part | todo
                if len(part) >= HOLLOW:
                    found |= part
                    parts.append(part)
            self.hollow = now, found, parts
        return self.hollow[1]

    def wide(self, place):
        """Whether it is open around this place, so that monsters can come from several sides."""
        x, y, z = place
        return sum((x+a, y+h, z+b) in self.places for a in range(-2, 3) for b in range(-2, 3) for h in (-1, 0, 1)) >= WIDE

    def drive(self, at, rules):
        """Monsters drove him out of the cave here. Return whether he has had enough of it for good now."""
        near = min(self.driven, key=lambda p: dist(p, at), default=None)
        near = near if near and dist(near, at) <= 2*rules["caves"]["near"] else at
        self.driven[near] = self.driven.get(near, 0)+1
        return self.driven[near] == rules["caves"]["driven"]

    def dreaded(self, rules):
        """Where nobody should go: around caves that drove him out too often, or on this trip."""
        return [p for p, n in self.driven.items() if n >= rules["caves"]["driven"]] + list(self.wary)

    def shallow(self, place, rules):
        """Whether it is close enough to the surface to get out again."""
        return place[1] >= self.entrance[1]-rules["caves"]["deepest"]

    def closed(self, rules):
        """The caves he keeps out of: too deep, or with too many monsters."""
        found, bad = {p for p in self.caves() if not self.shallow(p, rules)}, self.dreaded(rules)
        for part in self.hollow[2]:
            if any(dist(p, q) <= rules["caves"]["near"] for q in bad for p in part):
                found |= part
        return found

    def frontier(self, here, rules):
        """The nearest part of a cavern that nobody has seen yet, and the way there. None when all is seen."""
        cost, parent = self.costs(here, self.shunned(rules), 0)
        left = {p for p in self.unseen-self.walked()-self.sky if p in cost and p[1] <= self.entrance[1]-rules["cover"]}
        for place in sorted(left, key=lambda p: (cost[p], p)):
            # A few places behind a pillar are not worth the way.
            if self.quiet(place, rules) and sum(dist(p, place) <= rules["caves"]["nook"] for p in left) >= rules["glimpse"]:
                return place, self.trace(parent, place)
        return None

    def seal(self, stand, direction):
        """He closed the way to a cave beside him. A later trip to the caverns can open it."""
        tunnel = next((t for t in self.tunnels if t["start"] == stand and t["direction"] == direction), None)
        if not tunnel:
            self.tunnels.append(tunnel := dict(start=stand, direction=direction))
        tunnel.update(length=0, why="cave")
        self.sealed.add(self.beyond(tunnel))

    def beyond(self, tunnel):
        """The first place that is not dug yet."""
        (x, y, z), (dx, dz) = self.head(tunnel), WAYS[tunnel["direction"]]
        return x+dx, y, z+dz

    def breach(self, here, rules):
        """The nearest tunnel that ended at a cave nobody has opened yet, and the way there, or None."""
        cost, parent = self.costs(here, self.shunned(rules), 0)
        found = [(cost[head], t["start"], t["direction"], t) for t in self.tunnels if t["why"] == "cave" and (head := self.head(t)) in cost and self.beyond(t) not in self.sealed and self.quiet(head, rules, rules["detour"])
                 and self.shallow(head, rules) and all(dist(head, p) > 2*rules["caves"]["near"] for p in self.dreaded(rules))]
        if not found:
            return None
        tunnel = min(found, key=lambda f: f[:3])[3]
        return tunnel, self.trace(parent, self.head(tunnel))

    def stop(self, stand, place):
        """He closed the main way down here, with something at his heels."""
        self.places.discard(place)
        self.stops.add((stand, place))
        self.fresh.add((stand, place))

    def reopen(self, here, rules):
        """The nearest place where the main way down was closed on an earlier trip, and the way there, or None."""
        self.stops = {(stand, place) for stand, place in self.stops if place not in self.places}  # Somebody opened it.
        cost, parent = self.costs(here, self.shunned(rules), 0)
        found = min(((cost[stand], stand, place) for stand, place in self.stops-self.fresh if stand in cost), default=None)
        return found and (found[2], self.trace(parent, found[1]))

    def spare(self):
        """Ore he left alone because of a cave behind it. On a trip to the caverns that is no reason."""
        found = {at for at, why in self.refused.items() if why == "cave" and at in self.ores}
        for at in found:
            del self.refused[at]
            self.blind.pop(at, None)
        return found

    def openings(self, depth, rules, reach=None, busy=()):
        """The tunnels he could go on with or begin, each with how it ranks for this height. `reach` leaves out what lies that much further
        from it than the main way down comes. `busy` are heights where another agent digs. He keeps clear of those above and below too."""
        spine, found = self.spine(), []
        most = min((abs(p[1]-depth) for p in spine), default=0)+reach if reach is not None else float("inf")
        for i, place in enumerate(spine):
            # There has to be some ground overhead, and room beside the steps.
            if place[1] > self.entrance[1]-rules["cover"] or not self.quiet(place, rules):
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
        # First what lies at the wanted height, so that he does not climb about: a tunnel he has begun, branches across a tunnel, a new tunnel off the stairs, then a longer one.
        options = [((off//rules["apart"], 1, off, *rest), dict(start=place, direction=direction, length=0, why="")) for off, *rest, place, direction in found]
        for t in self.tunnels:
            off = abs(t["start"][1]-depth)
            if not t["why"] and self.head(t) in self.places:
                options.append(((off//rules["apart"], -1, off, t["start"], t["direction"]), t))
            if not t["why"] or self.head(t) not in self.places:
                continue
            if t["why"] == ENOUGH and "limit" not in t and t["length"] < rules["length"] and self.clearance(self.head(t), t["direction"], rules["length"]-t["length"], rules) >= rules["apart"]:
                options.append(((off//rules["apart"], 2, off, t["length"], t["start"], t["direction"]), t))
            if "limit" in t:
                # Branches have none of their own, but they grow as well.
                if t["why"] == ENOUGH and t["length"] < rules["branch"] and (more := self.clearance(self.head(t), t["direction"], rules["branch"]-t["length"], rules)) >= rules["apart"]:
                    options.append(((off//rules["apart"], 2, off, t["length"], t["start"], t["direction"]), dict(t, limit=t["length"]+more)))
                continue
            dx, dz = WAYS[t["direction"]]
            # Where it ended at water or a cave, he keeps away from its end.
            for k in range(rules["apart"], t["length"]+1-2*(t["why"] != ENOUGH), rules["apart"]):
                x, y, z = place = t["start"][0]+dx*k, t["start"][1], t["start"][2]+dz*k
                if place not in self.places or {place, (x, y+1, z)} & self.lights:
                    continue
                for direction, (a, b) in WAYS.items():
                    if a*dx+b*dz or any(o["start"] == place and o["direction"] == direction for o in self.tunnels):
                        continue
                    room = self.clearance(place, direction, rules["branch"], rules)
                    if room >= rules["apart"]:
                        options.append(((off//rules["apart"], 0, off, k, t["start"], t["direction"], direction), dict(start=place, direction=direction, length=0, why="", limit=room)))
        return [(rank, t) for rank, t in options if abs(t["start"][1]-depth) <= most and all(abs(t["start"][1]-y) >= rules["apart"] for y in busy)]

    def offers(self, goal, rules, busy=()):
        """Whether there is still something to find for this: a tunnel to dig near its height, or ore he knows and can get at."""
        if not self.toured or self.openings(rules["depths"][goal], rules, rules["reach"], busy) or goal in rules["precious"] and self.deepen(rules["depths"][goal], rules, False):
            return True
        found = (top := self.beside(self.entrance, 6)) and self.ore(top, rules, True, goal)
        return bool(found) and self.ores[found[0]].endswith(goal.removeprefix("raw_")+"_ore")

    def tunnel(self, depth, rules, reach=None, busy=()):
        """The tunnel to go on with, or a new one off the main way down at about this height. None when there is no room."""
        options = self.openings(depth, rules, reach, busy)
        if options and (top := self.beside(self.entrance, 6)):
            cost, _ = self.costs(top, self.caves())
            options = [o for o in options if self.head(o[1]) in cost]  # Not what lies beyond a cave.
        if not options:
            return None
        _, tunnel = min(options, key=lambda option: option[0])
        if old := next((t for t in self.tunnels if (t["start"], t["direction"]) == (tunnel["start"], tunnel["direction"])), None):
            old.update(tunnel)
            tunnel = old
        else:
            self.tunnels.append(tunnel)
        tunnel["why"] = ""
        return tunnel

    def clearance(self, start, direction, most, rules):
        """How far he can dig from here before he comes close to another open place, his room or a spawner."""
        (x, y, z), (dx, dz) = start, WAYS[direction]
        used = self.places | ({at for _, at in self.room.placed} if self.room else set())
        for i in range(1, most+1):
            if not self.quiet((x+dx*i, y, z+dz*i), rules):
                return i-1
            if any((x+dx*i-dz*side, y+up, z+dz*i+dx*side) in used for side in (-1, 0, 1) for up in range(-2, 3)):
                return max(0, i-2)
        return most

    @staticmethod
    def limit(tunnel, rules):
        return tunnel.get("limit", rules["length"])

    def plot(self, rules):
        """Choose where the room goes: beside the main way down, near the wanted height, with nothing open around it."""
        spine, found = self.spine(), []
        for i, place in enumerate(spine):
            if place[1] > self.entrance[1]-rules["cover"] or not self.quiet(place, rules) or {place, (place[0], place[1]+1, place[2])} & self.lights:
                continue
            along = [q for q in spine[max(0, i-1):i+2] if q != place]
            for n, (direction, (dx, dz)) in enumerate(WAYS.items()):
                if any((q[0]-place[0])*dx + (q[2]-place[2])*dz for q in along) or (place, direction) in self.nooks:
                    continue
                around = MiningRoom.ground(place, direction)
                # The steps themselves pass beside the first block.
                if not any(p in self.places and p not in spine for p in around):
                    found.append((abs(place[1]-rules["room"]["depth"]), n, place, direction))
        if not found:
            return False
        *_, place, direction = min(found)
        self.room = MiningRoom("mining room", place, direction)
        return True

    def ready(self):
        return self.room is not None and self.room.ready()

    def lacking(self, stations):
        """The furniture a room still needs, also when there is no room yet."""
        return self.room.lacking(stations) if self.room else dict(stations)

    def held(self):
        """Everything in the chests of the room when they were last open."""
        return self.room.held() if self.room else Counter()

    def cells(self, tunnel, rules, most, down=0):
        """The next blocks of ground to clear."""
        dx, dz = WAYS[tunnel["direction"]]
        x, y, z = self.head(tunnel, down)
        return [(x+dx*i, y-down*i, z+dz*i) for i in range(1, min(most, self.limit(tunnel, rules)-tunnel["length"])+1)]


def fillers(stock, knowledge):
    """What he carries that can close a hole in a floor: rubble that does not fall."""
    blocks = knowledge.mechanics["blocks"]
    return {n: stock[n] for n in blocks["rubble"] if stock.get(n) and n not in blocks["falls"]}


def excess(stock, knowledge):
    """How much of each kind of rubble he may throw away. A few pieces stay, to close holes with."""
    solid = fillers(stock, knowledge)
    extra = max(0, sum(solid.values())-knowledge.policy["mine"]["filler"])
    return {n: k for n in knowledge.mechanics["blocks"]["rubble"] if (k := min(stock.get(n, 0), extra) if n in solid else stock.get(n, 0)) > 0}


def shortage(stock, rules, among=None):
    """What there is least of, compared with what we want to have. The one listed first wins a tie. Charcoal is as good as coal.
    `among` leaves only some to choose from. None when there are none."""
    return min((n for n in rules["wants"] if among is None or n in among), key=lambda name: plenty(name, stock, rules), default=None)


def plenty(name, stock, rules):
    """What part of the wanted amount there is. Below one we are low on it."""
    return (stock.get(name, 0) + (stock.get("charcoal", 0) if name == "coal" else 0))/rules["wants"][name]


def harvested(held, shares, knowledge):
    """What was mined and lies in the room, for somebody who comes to fetch it: all ore and ingots, coal above the share that stays, and
    what is of no use there. Wood, torches, tools and furniture stay for the next trip."""
    metal = {name for pair in smelted(knowledge).items() for name in pair}
    found = {name: n for name, n in held.items() if n > 0 and name in metal and name not in shares}
    return found | {name: held[name]-most for name, most in shares.items() if held.get(name, 0) > most} | treasures(held, knowledge)


def treasures(held, knowledge):
    """What lies in the mining room and is of no use there, such as diamonds. Ore, ingots and the supplies have rules of their own."""
    room, mechanics = knowledge.policy["mine"]["room"], knowledge.mechanics
    used = {*mechanics["blocks"]["rubble"], *knowledge.planks, *room["keeps"], *room["stations"], *mechanics["weapons"]}
    used |= {name for names in mechanics["tools"].values() for name in names} | {name for pair in smelted(knowledge).items() for name in pair}
    used |= {name for goal in room["supplies"] for name in family(goal, knowledge)}
    return {name: n for name, n in held.items() if n > 0 and name not in used and not name.endswith(("_pickaxe", "_shovel"))}


def smelted(knowledge):
    """What can be made of what is dug in the furnace: raw item to product."""
    return {rule["inputs"][0]["item"]: name for name, rule in knowledge.recipes.items() if rule.get("smelt") and rule["inputs"][0]["item"].startswith("raw_")}


def worth(stock, knowledge):
    """Ingots count like the ore they were made of."""
    total = Counter(stock)
    for raw, product in smelted(knowledge).items():
        total[raw] += total[product]
    return total


def charge(stock, knowledge):
    """What to put in the furnace: (raw item, how many, fuel), or None. Some coal is kept for torches."""
    rules = knowledge.policy["mine"]
    if stock.get("coal", 0)+stock.get("charcoal", 0) < rules["room"]["reserve"]:
        # Without fuel nothing else works, so logs become charcoal first. Some stay for tools and torches.
        log = max(knowledge.tree_logs, key=lambda n: stock.get(n, 0))
        spare = sum(stock.get(n, 0) for n in knowledge.tree_logs)-rules["room"]["logs"]
        if stock.get("charcoal"):
            n, fuel = burns("charcoal", knowledge)*min(2, stock["charcoal"]), "charcoal"
        else:
            n, fuel = burns("charcoal", knowledge), knowledge.wood[log]["product"]
        if (n := min(n, spare, stock.get(log, 0)-2)) >= 4:
            return log, n, fuel
    raws = sorted((n for n in smelted(knowledge) if stock.get(n)), key=lambda n: (n not in rules["wants"], list(rules["wants"]).index(n) if n in rules["wants"] else 0, n))
    for fuel, spare in (("charcoal", 0), ("coal", rules["room"]["reserve"])):
        lumps = stock.get(fuel, 0)-spare
        if raws and lumps > 0:
            return raws[0], min(stock[raws[0]], knowledge.policy["outpost"]["stack"], int(lumps*burns(fuel, knowledge))), fuel
    return None


def burns(fuel, knowledge):
    """How many things one piece of this fuel smelts."""
    fuels = knowledge.mechanics["fuels"]
    return fuels.get(fuel, fuels["$planks"])


def lumps(quantity, fuel, knowledge):
    """How much of a fuel it takes."""
    return ceil(quantity/burns(fuel, knowledge))
