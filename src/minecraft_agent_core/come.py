"""Walk to a player over ground learned on the way. Unseen ground is a guess that is never walked on."""
import heapq
from collections import Counter
from math import floor, hypot

from ai_agent_core.task_core import Task, TaskBlocked, TaskRun
from minecraft_interface.player import DIRECTIONS
from minecraft_knowledge.vanilla import DEFAULT
from .atlas import LOW, STEERED, WALKABLE
from .experience import Experience

# Refusals that leave Adam standing. Anything else ends the connection.
SOFT = {"terrain-obstruction", "unsafe-ledge", "unstable-start", "start-mismatch", "route-changed", "stalled",
        "outside-tolerance", "server-correction", "walk-timeout", "swim-failed", "no-sight", "unsafe-target"}
HEIGHTS = {".": 0, "p": 0, "+": 1, "-": -1}
SEARCHED = 60000  # Places looked at before a route search gives up.
OPEN = 150  # Known ground below a drop that cannot be a pit.
GLIDE = 24  # Blocks of ice he crosses in one go.
AHEAD = 2  # Moves he may add on charted ground before he looks around again.
CIRCLES = 4  # Times he may stand on the same block on the way to a fixed place.
STEP = 1.5  # A player this far above or below still counts as beside.


class Ground:
    """Heights of standable columns and what blocked the rest, from surveys taken at several heights."""
    def __init__(self, atlas=None, experience=None, rules=None):
        """The atlas adds exact heights for whole chunks. Without one, only the surveys here count."""
        rules = rules or {}
        self.atlas, self.experience = atlas, experience or Experience()
        self.drops = bool(atlas) and rules.get("drop", 0) >= 2 and not self.experience.avoid("drop")
        self.strokes = self.experience.reach("swim", rules["first_swim"], rules["swim"]) if atlas and rules.get("swim") else 0
        self.level = {}
        self.marks = {}
        self.thick = set()  # Leaves he could not cut.
        self.refused = set()
        self.careful = set()  # Where going over steps in one go was not safe. From there he takes them one by one.
        self.pits = {}  # Whether there is a way on from below a drop.

    def observe(self, sample):
        x, y, z = sample["center"]
        self.record(sample["rows"], x-5, y, z-5)

    def record(self, rows, x, y, z):
        """Take in a grid of columns seen from height y, starting at its lowest corner."""
        for j, row in enumerate(rows):
            for i, symbol in enumerate(row):
                cell = x+i, z+j
                if symbol in HEIGHTS:
                    self.level[cell] = y+HEIGHTS[symbol], symbol == "p"
                    self.marks.pop(cell, None)
                    continue
                height, grown = self.level.get(cell, (None, False))
                # Grass on a step hides the ground from one block above or below.
                if grown and (symbol, height) in (("#", y+1), ("v", y-1)):
                    continue
                # Ground seen from its own height is not disproved by a view from another.
                if height is not None and (symbol == "#" and height > y+1 or symbol == "v" and height < y-1
                                           or symbol == "?" and height != y):
                    continue
                self.level.pop(cell, None)
                self.marks[cell] = symbol, y

    def enter(self, cell, height, plants):
        """Return height, cost and certainty for walking into a column, or None."""
        here = self.level.get(cell)
        charted = self.atlas.at(cell) if self.atlas else None
        if charted and not (here and abs(here[0]-height) <= 1 and here[0] != charted[0]):
            # Heights in the atlas are exact, so slopes and plants on them are no riddle.
            top, kind = charted
            if kind == "L" and abs(top-height) <= 1 and cell not in self.thick:
                return top, 6, True
            if kind not in WALKABLE:
                return None
            brush = 1 + 3*self.experience.trouble("plants") if kind == "p" else 0
            if kind == "f" and top < height:
                return None  # A fall would trample it.
            if abs(top-height) <= 1:
                return top, 1 + (top != height) + brush/2 + (kind == "f"), True
            if top == height-2 and kind not in STEERED and self.drops and self.roomy(cell, top):
                return top, 4 + 6*self.experience.trouble("drop"), True
            return None
        if here:
            top, grown = here
            # Climbing and dropping need clear feet at both ends.
            if abs(top-height) > 1 or top != height and (grown or plants):
                return None
            return top, 1 + (top != height), True
        if cell not in self.marks:
            coarse = self.atlas.guess(cell) if self.atlas else None
            if coarse and coarse[1] == "~":
                return None  # Water seen from afar is water.
            return height, 1.5 if not coarse or coarse[1] in WALKABLE else 5, False
        symbol, seen = self.marks[cell]
        # A wall from below may be ground from above. Fluids and hazards never are.
        if symbol == "#" and height > seen or symbol == "v" and height < seen or symbol == "?" and height != seen:
            return height, 3, False
        return None

    def roomy(self, cell, height):
        """A drop of two cannot be climbed again. There must be a way up again, or so much ground that it is no pit."""
        if cell in self.pits:
            return self.pits[cell]
        found, queue, out = {cell}, [(cell, height)], False
        while queue and len(found) < OPEN and not out:
            (x, z), y = queue.pop()
            for dx, dz in DIRECTIONS.values():
                side = x+dx, z+dz
                column = self.atlas.at(side)
                if side not in found and column and column[1] in WALKABLE and abs(column[0]-y) <= 1:
                    found.add(side)
                    queue.append((side, column[0]))
                    out = out or column[0] >= height+2
        self.pits[cell] = (out or len(found) >= OPEN) and len(found) >= 12
        return self.pits[cell]

    def crossing(self, cell, height, dx, dz):
        """The far bank of a straight, narrow stretch of water, with its cost, or None."""
        if not self.strokes:
            return None
        x, z = cell
        first = self.atlas.at((x+dx, z+dz))
        if not first or first[1] != "~" or height-first[0] not in (1, 2):
            return None
        for n in range(2, self.strokes+2):
            column = self.atlas.at((x+dx*n, z+dz*n))
            if not column:
                return None
            if column == first:
                continue
            if column[1] in WALKABLE and column[1] not in STEERED and column[0] == first[0]+1:
                return ((x+dx*n, z+dz*n), column[0]), (6 + 2*n)*(1 + 2*self.experience.trouble("swim"))
            return None
        return None

    def known(self, cell, height):
        charted = self.atlas.at(cell) if self.atlas else None
        return self.level.get(cell, (None,))[0] == height or bool(charted and charted[1] in WALKABLE+"L" and charted[0] == height)

    def headroom(self, cell, height, side, top):
        """Extra cost of a step up or down for what hangs over the lower side, or None when it cannot be done."""
        if not self.atlas or height == top:
            return 0
        low, floor_ = (cell, height) if height < top else (side, top)
        charted = self.atlas.at(low)
        if not charted or charted[0] != floor_ or charted[1] not in LOW:
            return 0
        return 6 if charted[1] == "l" and low not in self.thick else None

    def steered(self, cell):
        charted = self.atlas.at(cell) if self.atlas else None
        return bool(charted) and charted[1] in STEERED

    def hesitate(self, path):
        """Take these steps one by one from now on. Return whether that is anything new."""
        cell = path[0][0], path[0][2]
        if self.steered(cell) or cell in self.careful:
            return False
        self.careful |= {(x, z) for x, _, z in path}
        return True

    def leafy(self, cell, height):
        return bool(self.atlas) and self.atlas.at(cell) == (height, "L") and self.level.get(cell, (None,))[0] != height

    def path(self, start, goal, near, reach):
        """Cheapest path to within reach of the goal. Without one, what stopped him where he would come nearest."""
        x, y, z = start
        gx, gy, gz = goal
        origin = (x, z), y
        queue, cost, parent, met = [(0, 0, origin)], {origin: 0}, {origin: None}, {}
        while queue and len(cost) < SEARCHED:
            _, spent, node = heapq.heappop(queue)
            if spent != cost[node]:
                continue
            cell, height = node
            known = self.known(cell, height)
            if (hypot(cell[0]+.5-gx, cell[1]+.5-gz) <= near and (near < 1 or cell != (floor(gx), floor(gz)))
                    and (not known or gy is None or abs(height-gy) <= STEP)):
                path = []
                while node:
                    path.append(node)
                    node = parent[node]
                return path[::-1], set()
            for dx, dz in DIRECTIONS.values():
                side = cell[0]+dx, cell[1]+dz
                if (cell, side) in self.refused or max(abs(side[0]-x), abs(side[1]-z)) > reach:
                    continue
                step = self.enter(side, height, self.level.get(cell, (0, False))[1])
                room = self.headroom(cell, height, side, step[0]) if step else None
                if step and room is not None:
                    target, total = (side, step[0]), spent+step[1]+room
                elif self.atlas and known and (bank := self.crossing(cell, height, dx, dz)) and (cell, bank[0][0]) not in self.refused:
                    target, total = bank[0], spent+bank[1]
                else:
                    charted = self.atlas.at(side) if self.atlas else None
                    met[side] = (charted or self.atlas and self.atlas.guess(side) or (0, None))[1] or self.marks.get(side, ("#",))[0]
                    continue
                if total < cost.get(target, float("inf")):
                    cost[target], parent[target] = total, node
                    way = hypot(target[0][0]+.5-gx, target[0][1]+.5-gz)
                    heapq.heappush(queue, (total + max(0, way-near), total, target))
        far = lambda cell: hypot(cell[0]+.5-gx, cell[1]+.5-gz)
        reached = {cell for cell, _ in cost}
        nearest = min((far(cell) for cell in met if cell not in reached), default=0)
        return None, {kind for cell, kind in met.items() if cell not in reached and far(cell) <= nearest+1}


def leg(ground, start, path, steps, health):
    """Action, plan and cells for the known part of a path, up to the first height change. None if unknown."""
    x, y, z = start
    steered = len(path) > 1 and (ground.steered((x, z)) or ground.steered(path[1][0]))
    if len(path) > 1 and (steered or (x, z) not in ground.careful):
        way = [((x, z), y)]
        for cell, height in path[1:(GLIDE if steered else steps)+1]:
            (a, b), before = way[-1]
            if (not ground.known(cell, height) or ground.leafy(cell, height) or abs(height-before) > 1 or abs(cell[0]-a) + abs(cell[1]-b) > 1
                    or ground.headroom((a, b), before, cell, height)):
                break
            way.append((cell, height))
        # Level ground is for walking. Up and down he goes in one go, instead of stopping on every step.
        if len(way) > 1 and (steered or len(way) > 2 and any(h != y for _, h in way)):
            return ("glide", dict(path=[[cx, h, cz] for (cx, cz), h in way], minimumHealth=health, daylightOnly=True),
                    [cell for cell, _ in way])
    cells = [(x, z)]
    for cell, height in path[1:steps+1]:
        if not ground.known(cell, height) or ground.steered(cell):
            break
        if ground.leafy(cell, height):
            if len(cells) > 1:
                break
            return "trim", dict(to=[cell[0], height, cell[1]]), [(x, z), cell]
        gap = abs(cell[0]-cells[-1][0]) + abs(cell[1]-cells[-1][1])
        if height != y or gap > 1:
            if len(cells) > 1:
                break
            if gap == 1 and ground.headroom((x, z), y, cell, height):
                # He cuts the leaves over the lower side first.
                return "trim", dict(to=[cell[0], height, cell[1]]), [(x, z), (x, z) if height > y else cell]
            way = next(name for name, (dx, dz) in DIRECTIONS.items() if (dx*gap, dz*gap) == (cell[0]-x, cell[1]-z))
            plan = dict(direction=way, start=[x, y, z], minimumHealth=health, daylightOnly=True)
            if gap > 1:
                return "swim", dict(plan, cells=gap-1, rise=height-y), [(x, z), cell]
            if height == y-2:
                plan["depth"] = 2
            return "up" if height > y else "down", plan, [(x, z), cell]
        cells.append(cell)
    if len(cells) == 1:
        return None
    return "navigate", dict(path=cells, y=y, extended=True, minimumHealth=health, daylightOnly=True), cells


class ComeHere:
    """Survey, walk the known part of the best route, repeat. Every leg is checked live by the adapter."""
    def __init__(self, command, attend, say, knowledge=None, *, goal=None, within=None, near=None, legs=None, food=False,
                 atlas=None, experience=None):
        self.knowledge = knowledge or DEFAULT
        self.rules = self.knowledge.policy["requests"]["come"]
        self.rules = dict(self.rules, **{k: v for k, v in dict(range=within, near=near, legs=legs).items() if v})
        self.food = food  # A walk to food is allowed while very hungry.
        self.command, self.attend, self.say = command, attend, say
        # The middle of a fixed block to stand beside. Without one, follow the owner.
        self.goal = goal and (goal[0]+.5, goal[1], goal[2]+.5)
        self.ground = Ground(atlas, experience, self.knowledge.policy["travel"])
        self.move = None
        self.path, self.ahead = [], 0
        self.legs = self.refusals = 0
        self.closest = float("inf")  # A refusal counts for less while he still gets nearer.
        self.visits = Counter()
        self.near = self.announced = False
        self.reason = "blocked"
        actions = frozenset({"survey", "navigate", "up", "down", "swim", "glide", "trim"})
        self.actions = actions
        self.run = TaskRun(Task(f"Stand within {self.rules['near']} blocks of {goal or 'the owner'}", actions,
                                2*(self.rules["legs"]+self.rules["refusals"])+4))

    async def execute(self):
        return await self.run.execute(self.explained, lambda: self.near, capabilities=self.actions)

    async def explained(self):
        try:
            return await self.step()
        except TaskBlocked as stop:
            self.reason = stop.reason
            raise

    def following(self):
        """A player may lead him over the same place many times. A fixed goal may not."""
        return self.goal is None

    async def step(self):
        if self.move:
            return await self.walk()
        passed, events = await self.command("survey", None)
        if not passed:
            raise RuntimeError(f"survey stopped ({events[-1]['result'].get('failure')})")
        ready, result = events[1], events[-1]["result"]
        if ready["dimension"] != "overworld":
            raise TaskBlocked("Only the overworld is supported", "blocked")
        sample, speaker = result["survey"], self.goal or (result.get("speaker") or {}).get("position")
        x, y, z = here = ready["state"]["position"]
        if not speaker or hypot(speaker[0]-x, speaker[2]-z) > self.rules["range"]:
            raise TaskBlocked("Too far away" if self.goal else "Owner is not in sight", "unseen")
        if hypot(speaker[0]-x, speaker[2]-z) <= self.rules["near"] and (speaker[1] is None or abs(speaker[1]-y) <= STEP):
            self.near = True
            return f"Arrived at {tuple(floor(n) for n in here)}"
        if (left := hypot(speaker[0]-x, speaker[2]-z)) < self.closest-1:
            self.closest, self.refusals = left, 0
        if self.legs >= self.rules["legs"]:
            raise TaskBlocked("Travel budget reached", "tired")
        chunk = result.get("chunkSurvey")
        if chunk:
            self.ground.record(chunk["rows"], *chunk["origin"])
        self.ground.observe(sample)
        if result.get("afloat"):
            self.move = "swim", dict(ashore=True, daylightOnly=False), []
            return "Next: swim ashore"
        start = tuple(sample["center"])
        self.visits[start] += 1
        self.stood = start
        if self.visits[start] > CIRCLES and not self.following():
            raise TaskBlocked("Walking in circles", "blocked")
        # Aim inside the limit, so stopping a little short still counts.
        path, met = self.ground.path(start, speaker, self.rules["near"]-.25, self.rules["range"]+16)
        if path is None:
            raise TaskBlocked("No safe route", "water" if "~" in met else "blocked")
        if not self.announced:
            self.announced = True
            await self.say("coming")
        self.path, self.ahead = path, 0
        self.move = leg(self.ground, start, path, self.rules["leg_steps"], ready["state"]["health"])
        if self.move is None:
            raise TaskBlocked("No known ground to walk on", "blocked")
        return f"Next: {self.move[0]} toward the owner"

    def go_on(self, state):
        """Take the next move of the same route without another survey, while the ground is known and the goal stands still."""
        if self.following() or not state or self.ahead >= AHEAD or self.legs >= self.rules["legs"]:
            return
        x, y, z = state["position"]
        here = (floor(x), floor(z)), y
        if here not in self.path:
            return
        rest = self.path[self.path.index(here):]
        move = leg(self.ground, (floor(x), int(y), floor(z)), rest, self.rules["leg_steps"], state["health"])
        if move and move[0] in ("navigate", "up", "down", "glide"):
            self.path, self.move = rest, move
            self.ahead += 1

    async def walk(self):
        action, plan, cells = self.move
        if self.food and action not in ("swim", "trim"):
            plan["forFood"] = True
        self.move = None
        passed, events = await self.command(action, plan)
        result = events[-1]["result"]
        failure = result.get("failure")
        if failure == "interrupted" or passed and (result.get("movement") or {}).get("halted"):
            if await self.attend():
                raise TaskBlocked("Owner asked to stop", "stopped")
            return "Heard the owner. Continuing"
        if failure == "daylight-required":
            raise TaskBlocked("Too dark to walk", "dark")
        if failure in ("health-dropped", "survival-stop"):
            raise TaskBlocked("Health or hunger too low to walk", "hurt")
        self.legs += 1
        if action == "trim" and self.ground.atlas:
            cell = cells[1]
            if passed:
                self.ground.atlas.cleared(cell)
                self.visits[tuple(self.stood)] -= 1  # He is not going round in circles.
                return "Cut some leaves out of the way"
            self.ground.thick.add(cell)
            return "These leaves cannot be cut. Trying another way"
        if passed:
            self.go_on(result.get("state"))
            return f"{action} finished"
        if failure not in SOFT:
            raise RuntimeError(f"{action} stopped ({failure})")
        if action == "glide" and failure != "server-correction" and self.ground.hesitate(plan["path"]):
            return f"Not in one go ({failure}). Step by step"
        self.refusals += 1
        if self.refusals >= self.rules["refusals"]:
            raise TaskBlocked("Too many refused routes", "blocked")
        if not cells:
            return "Still in the water. Trying again"
        if action == "glide" and failure == "server-correction":
            return "Put back by the server. Going on from here"
        done = min(result.get("completed") or 0, len(cells)-2)
        self.ground.refused.add((cells[done], cells[done+1]))
        return f"{action} refused ({failure}). Trying another way"
