"""What is known of a mine, and what to do in it next. Only places that were seen open or dug by the agent are walked on."""
import heapq
import json
from collections import Counter
from copy import deepcopy
from math import ceil, dist
from pathlib import Path

from ai_agent_core import state
from .bases import WAYS, MiningRoom, family

SEEN = 24  # Beyond this many steps in one go he looks around again.
GLOW = 14  # How far the adapter notices torches, in blocks.
PORCH = 8  # Steps under the open sky that still belong to the mine.
ENOUGH = "it is long enough"
AGAIN = {"no way there", "hidden", "refused", "unknown", "floor"}  # Reasons that another trip may find gone.
CAVE = 3   # What an open place costs per way out beyond two. Stairs and tunnels are narrow, caves are not.


class Mining:
    """One trip down and back. Remembers how far it got across danger and calls."""
    def __init__(self, goal=None, quota=None):
        self.quota, self.found = quota, {}  # How much of the goal was ordered, or None for a full trip. What he brought home.
        self.goal = goal                # What we are short of, or None until the planner has looked.
        self.fitted = self.told = self.started = False
        self.phase = "down"             # down, up or home.
        self.why = ""
        self.fights = 0                 # Won so far.
        self.build = False              # Whether he carries what a room needs.
        self.visit, self.walks = None, 0  # Why he is on the way to the room, and how many tries that took.
        self.done = set()               # Reasons for a visit that need no other one on this trip.
        self.dug = 0                    # Blocks of tunnel on this trip.
        self.before = None              # What he carried at the start.
        self.haul = False               # Whether he only fetches what lies in the room.
        self.entry, self.finished, self.trouble = None, False, ""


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
                self.spawners = {tuple(p) for p in value["spawners"]}
                self.sky = {tuple(p) for p in value["sky"]}
                self.lights = {tuple(p) for p in value.get("lights", ())}
                self.toured, self.trips = bool(value["toured"]), int(value["trips"])
                self.nooks = [(tuple(at), str(way)) for at, way in value.get("nooks", ())]
                if room := value.get("room"):
                    self.room = MiningRoom.restore("mining room", room)  # Raises when it makes no sense.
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
        self.lights = set()
        self.room, self.nooks = None, []  # The room he made, and places where none could be.
        self.tries, self.reviewed = {}, None  # How often he gave up on an ore, and the trip on which he went over them.
        self.blind = {}  # Ore he could not reach, and where he stood then. Forgotten between sessions.
        self.shut, self.doubts = set(), set()  # Steps that were refused on this trip, and those that failed once.

    def begin(self, entrance, tries=1):
        """Start a trip. Another entrance is another mine. Ore he gave up on is tried on so many trips in all."""
        if self.entrance is None or dist(self.entrance, entrance) > 8:
            self.clear(tuple(entrance))
        self.shut.clear()
        self.doubts.clear()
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
        return deepcopy(dict(entrance=self.entrance, trips=self.trips, places=self.places, sky=self.sky, lights=self.lights, spawners=self.spawners, nooks=set(self.nooks),
                             ores=self.ores, refused=self.refused, tries=self.tries, tunnels={(t["start"], t["direction"]): t for t in self.tunnels},
                             room=dict(room=self.room.record()) if self.room else {}, toured=self.toured))

    def join(self, theirs):
        """Add what another agent has written since he last read the file."""
        base, ours, other = self.base, self.snapshot(), theirs.snapshot()
        if not base["entrance"] == ours["entrance"] == other["entrance"]:
            return  # Another mine. What he knows now replaces it.
        both = {key: state.merged(base[key], ours[key], other[key]) for key in
                ("places", "sky", "lights", "spawners", "nooks", "ores", "refused", "tries", "tunnels", "room")}
        # Each knows best what is too hard for the pickaxe he carries.
        for at in base["ores"].keys() & ours["ores"].keys():
            if ours["refused"].get(at) == "hard":
                both["refused"][at] = "hard"
            elif both["refused"].get(at) == "hard":
                del both["refused"][at]
        for key in ("places", "sky", "lights", "spawners", "ores", "refused", "tries"):
            setattr(self, key, both[key])
        self.nooks, self.tunnels = sorted(both["nooks"]), list(both["tunnels"].values())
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
        state.write(self.path, json.dumps(dict(version=3, entrance=self.entrance, toured=self.toured, trips=self.trips, places=sorted(self.places), sky=sorted(self.sky), room=self.room and self.room.record(), nooks=self.nooks, lights=sorted(self.lights),
                                         ores=sorted(self.ores.items()), refused=sorted(self.refused.items()), tries=sorted(self.tries.items()), tunnels=self.tunnels,
                                         spawners=sorted(self.spawners))) + "\n")
        self.read = self.stamp()

    def take(self, view, here):
        """Add what he sees from here. Ore close by that is not there any more has gone. In a corner it may only be out of sight."""
        sky = {tuple(p) for p in view["sky"]}
        # Outside, only the first steps belong to the mine.
        self.places |= {p for p in map(tuple, view["places"]) if p not in sky or self.entrance and dist(p, self.entrance) <= PORCH}
        self.sky = (self.sky - {tuple(p) for p in view["places"]}) | sky & self.places
        self.spawners |= {tuple(p) for p in view["spawners"]}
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

    def floors(self, at):
        """Whether this ore is part of a floor he walks on."""
        return (at[0], at[1]+1, at[2]) in self.places

    def ore(self, here, rules, filler=False, goal=None):
        """The next ore to dig: (ore, place to stand, cells to dig on the way there, path), or None.
        Ore in a floor is dug from beside it, or from the step below, and only with `filler` to close the hole.
        What he came for, the `goal`, is worth a longer way."""
        cost, parent = self.costs(here)
        found = []
        for at, name in self.ores.items():
            if at in self.refused or not self.quiet(at, rules["keep_off"]):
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
                            if at not in cells:
                                found.append((cost[base]+4*n, at, base, cells))
                            break
        if not found:
            return None
        wanted = goal.removeprefix("raw_")+"_ore" if goal else ""
        if goal:
            # Other common ore only when it is not far. Rare ore is worth the stairs.
            common = tuple(name.removeprefix("raw_")+"_ore" for name in rules["wants"])
            found = [f for f in found if self.ores[f[1]].endswith(wanted) or f[0] <= rules["aside"] or not self.ores[f[1]].endswith(common)]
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
    def head(tunnel):
        dx, dz = WAYS[tunnel["direction"]]
        x, y, z = tunnel["start"]
        return x+dx*tunnel["length"], y, z+dz*tunnel["length"]

    def openings(self, depth, rules, reach=None, busy=()):
        """The tunnels he could go on with or begin, each with how it ranks for this height. `reach` leaves out what lies that much further
        from it than the main way down comes. `busy` are heights where another agent digs. He keeps clear of those above and below too."""
        spine, found = self.spine(), []
        most = min((abs(p[1]-depth) for p in spine), default=0)+reach if reach is not None else float("inf")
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
                continue  # Branches have none of their own.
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
        if not self.toured or self.openings(rules["depths"][goal], rules, rules["reach"], busy):
            return True
        found = (top := self.beside(self.entrance, 6)) and self.ore(top, rules, True, goal)
        return bool(found) and self.ores[found[0]].endswith(goal.removeprefix("raw_")+"_ore")

    def tunnel(self, depth, rules, reach=None, busy=()):
        """The tunnel to go on with, or a new one off the main way down at about this height. None when there is no room."""
        options = self.openings(depth, rules, reach, busy)
        if not options:
            return None
        _, tunnel = min(options, key=lambda option: option[0])
        tunnel["why"] = ""
        if tunnel not in self.tunnels:
            self.tunnels.append(tunnel)
        return tunnel

    def clearance(self, start, direction, most, rules):
        """How far he can dig from here before he comes close to another open place, his room or a spawner."""
        (x, y, z), (dx, dz) = start, WAYS[direction]
        used = self.places | ({at for _, at in self.room.placed} if self.room else set())
        for i in range(1, most+1):
            if not self.quiet((x+dx*i, y, z+dz*i), rules["keep_off"]):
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
            if place[1] > self.entrance[1]-rules["cover"] or not self.quiet(place, rules["keep_off"]) or {place, (place[0], place[1]+1, place[2])} & self.lights:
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

    def cells(self, tunnel, rules, most):
        """The next blocks of ground to clear."""
        dx, dz = WAYS[tunnel["direction"]]
        x, y, z = self.head(tunnel)
        return [(x+dx*i, y, z+dz*i) for i in range(1, min(most, self.limit(tunnel, rules)-tunnel["length"])+1)]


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
