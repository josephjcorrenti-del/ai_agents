"""Where the known land ends, and where to look across the water. The explorers use it to chart a whole island."""
import heapq
import json
from collections import deque
from math import floor, hypot
from pathlib import Path

from ai_agent_core import state
from .routes import DIRECTIONS

GRID = 4  # Blocks between the columns looked at, as in the coarse view of the atlas.
BESIDE = 3  # Close enough to someone in the water.


def cell_of(position):
    return floor(position[0]) // GRID, floor(position[-1]) // GRID


def point_of(cell):
    return cell[0]*GRID, cell[1]*GRID


def bearing(start, end):
    """The main direction from one point to another."""
    dx, dz = end[0]-start[0], end[1]-start[1]
    return max(DIRECTIONS, key=lambda name: DIRECTIONS[name][0]*dx + DIRECTIONS[name][1]*dz)


def lies(origin, cell, heading):
    """Whether a cell is on that side of the origin. Without a heading every side will do."""
    return heading is None or bearing((origin[0], origin[-1]), point_of(cell)) == heading


def around(cell):
    return [(cell[0]+dx, cell[1]+dz) for dx, dz in DIRECTIONS.values()]


class Chart:
    """What is left to chart. Keeps what was tried and the way back over the water between sessions."""
    def __init__(self, rules, path=None):
        self.rules, self.path = rules, path and Path(path)
        self.skipped, self.visited = set(), set()  # Chunks nobody could look at, and chunks of other land already tried.
        self.headings = set()  # Directions in which there was nothing but water.
        self.away = []  # Crossings since home: where he set out and where he landed.
        self.cells, self.heights = {}, {}
        self.shut = set()  # Land he could not get to in this session.
        if self.path:
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
                pairs = lambda rows: [(int(a), int(b)) for a, b in rows]
                skipped, visited = set(pairs(value["skipped"])), set(pairs(value["visited"]))
                headings, away = {str(h) for h in value["headings"]} & set(DIRECTIONS), [tuple(pairs(trip)) for trip in value["away"]]
                if all(len(trip) == 2 for trip in away):
                    self.skipped, self.visited, self.headings, self.away = skipped, visited, headings, away
            except (OSError, ValueError, KeyError, TypeError):
                pass

    def save(self):
        if self.path:
            state.write(self.path, json.dumps(dict(version=1, skipped=sorted(self.skipped), visited=sorted(self.visited),
                                             headings=sorted(self.headings), away=self.away)) + "\n")

    def read(self, atlas):
        """Take in the atlas: land, open water or something else for every fourth column."""
        self.cells, self.heights = {}, {}
        for record in atlas.every():
            (cx, cz), step, kinds = record["chunk"], record["step"], record["kinds"]
            for j in range(16 // GRID):
                for i in range(16 // GRID):
                    kind = kinds[j*GRID//step*(16//step) + i*GRID//step]
                    if kind in "?v":  # A drop hides what is down there.
                        continue
                    self.heights[cx*4+i, cz*4+j] = record["heights"][j*GRID//step*(16//step) + i*GRID//step]
                    self.cells[cx*4+i, cz*4+j] = "land" if kind in ".pLlcfd#" else "ice" if kind == "i" else "water" if kind == "~" else "other"

    def land(self, position, reach=3):
        """The land cell he stands on or next to. One at his own height goes first: beside a gully the nearest may be at the bottom of it."""
        x, z = cell_of(position)
        near = [(x+i, z+j) for i in range(-reach, reach+1) for j in range(-reach, reach+1) if self.cells.get((x+i, z+j)) in ("land", "ice")]
        level = [c for c in near if len(position) == 3 and position[1] is not None and abs(self.heights[c]-position[1]) <= self.rules["cliff"]//2]
        return min(level or near, key=lambda c: (hypot(c[0]-x, c[1]-z), c), default=None)

    def spread(self, starts, kind):
        """Every cell of a kind connected to the starts, nearest first, each with the one before it. Ice counts as land."""
        kinds = ("land", "ice") if kind == "land" else (kind,)
        came, queue = dict.fromkeys(starts), deque(starts)
        while queue:
            cell = queue.popleft()
            for side in around(cell):
                if (side not in came and self.cells.get(side) in kinds and side not in self.shut
                        and (kind != "land" or abs(self.heights[side]-self.heights[cell]) <= self.rules["cliff"])):
                    came[side] = cell
                    queue.append(side)
        return came

    def ground(self, position):
        """All the land he can walk to from here."""
        start = self.land(position)
        if not start:
            return {}
        # From a peak or a ledge every neighbour may look too steep. He got up there, so he gets down as well.
        # Over water or up a cliff he does not.
        starts = [start]
        for cell in starts:
            for side in around(cell):
                if (side not in starts and max(abs(side[0]-start[0]), abs(side[1]-start[1])) <= 2 and side not in self.shut
                        and self.cells.get(side) in ("land", "ice") and self.heights[side]-self.heights[cell] <= self.rules["cliff"]):
                    starts.append(side)
        return self.spread(starts, "land")

    @staticmethod
    def way(came, cell):
        path = []
        while cell is not None:
            path.append(cell)
            cell = came[cell]
        return path[::-1]

    def frontier(self, ground, origin, ice=False, heading=None):
        """The nearest land beside a chunk nobody has seen, as (that chunk, the land cell), or None when all is charted.
        With `ice`, along the edge of a frozen sea instead. With a heading, only on that side of the origin."""
        for cell in ground:
            if (self.cells[cell] == "ice") != ice or not lies(origin, cell, heading):
                continue
            x, z = point_of(cell)
            if hypot(x-origin[0], z-origin[-1]) > self.rules["reach"]:
                continue
            for side in around(cell):
                chunk = side[0] // 4, side[1] // 4
                if side not in self.cells and chunk not in self.skipped:
                    return chunk, cell
        return None

    def close(self, cell):
        """He could not get to this place, so look for ways around it."""
        self.shut |= {(cell[0]+i, cell[1]+j) for i in (-1, 0, 1) for j in (-1, 0, 1)}

    def skip(self, chunk):
        self.skipped.add(tuple(chunk))
        self.save()

    def other(self, cell, ground, seen):
        """Whether this is land of its own that nobody has tried and more than a rock. Adds all of it to what was seen."""
        if cell in ground or cell in seen:
            return False
        whole = self.spread([cell], "land")
        seen.update(whole)
        found = [c for c in whole if self.cells[c] == "land"]
        return len(found) >= self.rules["least"] and not any(c in ground or (c[0]//4, c[1]//4) in self.visited for c in found)

    def across(self, ground, origin, heading=None):
        """The nearest untried land over known water, as (coast cell, landing cell, blocks), or None."""
        coast = [c for c in ground if any(self.cells.get(s) == "water" for s in around(c))]
        came, queue, far, seen = dict.fromkeys(coast), deque(coast), dict.fromkeys(coast, 0), set()
        while queue:
            cell = queue.popleft()
            if far[cell]*GRID >= self.rules["out"]:
                break
            for side in around(cell):
                if side in came or side in seen:
                    continue
                kind = self.cells.get(side)
                if kind == "water":
                    came[side], far[side] = cell, far[cell]+1
                    queue.append(side)
                elif kind == "land" and side not in ground:
                    x, z = point_of(side)
                    if hypot(x-origin[0], z-origin[-1]) <= self.rules["reach"] and lies(origin, side, heading) and self.other(side, ground, seen):
                        return self.way(came, cell)[0], side, (far[cell]+1)*GRID
        return None

    def soonest(self, ground, here, origin):
        """The untried land he can be at first, walk and swim together, as (coast cell, landing cell, blocks), or None."""
        start = self.land(here)
        if start not in ground:
            return None
        walk, seen = {}, set()
        for cell, before in self.spread([start], "land").items():
            walk[cell] = 0 if before is None else walk[before]+1
        # Swimming takes about twice as long as walking.
        queue = [(steps, 0, cell, cell) for cell, steps in walk.items() if any(self.cells.get(s) == "water" for s in around(cell))]
        heapq.heapify(queue)
        done = set()
        while queue:
            cost, far, cell, coast = heapq.heappop(queue)
            if cell in done:
                continue
            done.add(cell)
            for side in around(cell):
                if side in done or side in seen or (far+1)*GRID > self.rules["out"]:
                    continue
                kind = self.cells.get(side)
                if kind == "water":
                    heapq.heappush(queue, (cost+2, far+1, side, coast))
                elif kind == "land" and side not in ground:
                    x, z = point_of(side)
                    if hypot(x-origin[0], z-origin[-1]) <= self.rules["reach"] and self.other(side, ground, seen):
                        return coast, side, (far+1)*GRID
        return None

    def homeward(self, ground, homeland, missed=()):
        """The shortest known crossing to the land where home is, as (coast cell, landing cell), or None.
        A bank he can climb goes before the foot of a cliff. Landings near `missed` ones are left out."""
        coast = [c for c in ground if any(self.cells.get(s) == "water" for s in around(c))]
        came, steep = self.spread(coast, "water"), None
        for cell in came:
            for side in around(cell):
                if side not in homeland or side in ground or any(max(abs(side[0]-m[0]), abs(side[1]-m[1])) <= self.rules["missed"] for m in missed):
                    continue
                route = self.way(came, cell)[0], side
                if self.cells[cell] == "water" and self.heights[side]-self.heights[cell] <= self.rules["bank"]:
                    return route
                steep = steep or route
        return steep

    def swim_to(self, ground, here, goal, wet, reach=64):
        """The shortest known swim to someone on other land or out on the water, as (coast cell, target cell), or None."""
        near = {c: None for c in ground if hypot(point_of(c)[0]-here[0], point_of(c)[1]-here[-1]) <= reach}
        if wet:
            x, z = cell_of(goal)
            there = {(x+i, z+j): None for i in (-1, 0, 1) for j in (-1, 0, 1) if self.cells.get((x+i, z+j)) == "water"}
        else:
            there = self.ground(goal)
        return self.homeward(near, there)

    def outward(self, ground, here, heading=None):
        """The nearest coast to set out from in a direction nobody has tried, as (direction, coast cell), or None."""
        options = []
        for name, (dx, dz) in DIRECTIONS.items():
            if name in self.headings or heading not in (None, name):
                continue
            coast = [c for c in ground if self.cells.get((c[0]+dx, c[1]+dz)) == "water"]
            if coast:
                cell = max(coast, key=lambda c: (c[0]*dx + c[1]*dz, c))
                x, z = point_of(cell)
                options.append((hypot(x-here[0], z-here[-1]), name, cell))
        return min(options)[1:] if options else None

    def sight(self, here, ground):
        """Land to be reached over the water from out here, nearest first, that is not the land he left."""
        start, seen = cell_of(here), set()
        far, queue = {start: 0}, deque([start])
        while queue:
            cell = queue.popleft()
            for side in around(cell):
                if side in far or side in seen or far[cell]*GRID >= 96:
                    continue
                kind = self.cells.get(side)
                if kind == "water":
                    far[side] = far[cell]+1
                    queue.append(side)
                elif kind == "land" and self.other(side, ground, seen):
                    return side
        return None

    def reached(self, cell):
        self.visited.add((cell[0] // 4, cell[1] // 4))
        self.save()

    @staticmethod
    def size(ground):
        xs, zs = [x for x, _ in ground], [z for _, z in ground]
        return (max(xs)-min(xs)+1)*GRID, (max(zs)-min(zs)+1)*GRID


def launches(atlas, near, reach=14):
    """Known places on the bank close to a point from which he can step into the water, nearest first."""
    found = []
    for x in range(near[0]-reach, near[0]+reach+1):
        for z in range(near[1]-reach, near[1]+reach+1):
            here = atlas.at((x, z))
            if not here or here[1] not in ".plc":
                continue
            for dx, dz in DIRECTIONS.values():
                beside = atlas.at((x+dx, z+dz))
                if beside and beside[1] == "~" and here[0]-beside[0] in (1, 2):
                    found.append((hypot(x-near[0], z-near[1]), (x, here[0], z)))
                    break
    return [place for _, place in sorted(found)]


class Voyage:
    """Swim out over open water in short legs. Every leg is planned on loaded water, and there is always land to make for."""
    LEGS = 60
    IDLE = 4  # Legs without getting nearer before he gives up on a place.
    TURNS = (0, 60, -60)

    def __init__(self, command, chart, atlas, start, *, target=None, heading=None, late=lambda: False, ending=None, tell=None, follow=None):
        self.command, self.chart, self.atlas, self.start = command, chart, atlas, start
        self.target, self.heading, self.late = target, heading, late
        self.ending, self.tell = ending, tell
        self.follow = follow  # Tells from a survey where someone floats that he swims to. None once they are ashore.
        self.back, self.stopped = False, None
        self.here = start

    async def turn(self):
        """Make for the place he set out from."""
        if not self.back:
            self.back, self.target = True, cell_of(self.start)
            if self.tell:
                await self.tell("turning")

    async def execute(self):
        """Return "landed" on other land, "back" on the land he left, "beside" someone he followed, or "adrift"."""
        misses, out = 0, False
        aim, closest, idle = None, 0, 0
        for _ in range(self.LEGS):
            passed, events = await self.command("survey", dict(view=self.chart.rules["view"]))
            if not passed:
                break
            x, _, z = self.here = events[1]["state"]["position"]
            self.chart.read(self.atlas)
            ground = self.chart.ground(self.start)
            if events[-1]["result"].get("afloat"):
                out = True
            elif out:
                return "back" if self.chart.land(self.here) in ground else "landed"
            if self.ending and not self.stopped and (ending := await self.ending()):
                self.stopped = ending
                if self.tell:
                    await self.tell("ashore")
                self.target, self.back = self.chart.land(self.here, 24) or cell_of(self.start), True
            spot = self.follow(events[-1]["result"]) if self.follow and not self.back else None
            if spot and out and hypot(spot[0]-x, spot[-1]-z) <= BESIDE:
                return "beside"
            if self.follow and not self.back and not spot:
                break  # Ashore, or out of sight.
            if self.target is None:
                self.target = self.chart.sight(self.here, ground)
                if self.target is None and (hypot(x-self.start[0], z-self.start[-1]) >= self.chart.rules["out"] or self.late()):
                    await self.turn()
            if spot:
                goal = spot[0], spot[-1]
            elif self.target:
                goal = tuple(n+.5 for n in point_of(self.target))
            else:
                dx, dz = DIRECTIONS[self.heading]
                goal = self.start[0]+dx*(self.chart.rules["out"]+GRID), self.start[-1]+dz*(self.chart.rules["out"]+GRID)
            left = hypot(goal[0]-x, goal[1]-z)
            if not spot:
                # Something may lie in between that the chart does not show.
                if aim != (goal, self.back) or left < closest-GRID:
                    aim, closest, idle = (goal, self.back), left, 0
                else:
                    idle += 1
                if idle >= self.IDLE:
                    if self.back:
                        break  # Any land will do now.
                    await self.turn()
                    continue
            if out and self.target and not spot and left <= 12:
                if (await self.command("swim", dict(ashore=True, daylightOnly=False, to=list(goal))))[0]:
                    continue
            if await self.leg(goal, left):
                misses = 0
                continue
            misses += 1
            if misses == 2 and out:
                await self.turn()
            if misses >= 4 or not out and misses >= 2:
                break
        if not out:
            return "back"
        return "back" if (await self.command("swim", dict(ashore=True, daylightOnly=False)))[0] else "adrift"

    async def leg(self, goal, left):
        """One stretch towards the goal, or to one side of it when something is in the way."""
        x, _, z = self.here
        far = max(3, min(self.chart.rules["leg"], left-6))
        for angle in self.TURNS:
            to = sway((x, z), goal, far, angle)
            passed, events = await self.command("cross", dict(to=list(to)))
            if passed:
                return True
            failure = events[-1]["result"].get("failure")
            if failure == "health-dropped":
                # Something out here hurts him. Make for the nearest land, new or old.
                away = lambda cell: hypot(point_of(cell)[0]-x, point_of(cell)[1]-z)
                if self.target is None or away(cell_of(self.start)) < away(self.target):
                    await self.turn()
            if failure not in ("no-water-route", "swim-failed"):
                return False
        return False


def sway(here, goal, far, degrees):
    """The block this far away, turned from the straight line to the goal."""
    from math import atan2, cos, radians, sin
    way = atan2(goal[1]-here[1], goal[0]-here[0]) + radians(degrees)
    return floor(here[0]+far*cos(way)), floor(here[1]+far*sin(way))
