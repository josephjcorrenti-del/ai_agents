"""Walk to a player over ground learned on the way. Unseen ground is a guess that is never walked on."""
import heapq
from math import floor, hypot

from ai_agent_core.task_core import Task, TaskBlocked, TaskRun
from minecraft_interface.player import DIRECTIONS
from minecraft_knowledge.vanilla import DEFAULT

# Refusals that leave Adam standing. Anything else ends the connection.
SOFT = {"terrain-obstruction", "unsafe-ledge", "unstable-start", "start-mismatch", "route-changed", "stalled",
        "outside-tolerance", "server-correction", "walk-timeout"}
HEIGHTS = {".": 0, "p": 0, "+": 1, "-": -1}
STEP = 1.5  # A player this far above or below still counts as beside.


class Ground:
    """Heights of standable columns and what blocked the rest, from surveys taken at several heights."""
    def __init__(self):
        self.level = {}
        self.marks = {}
        self.refused = set()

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
                height = self.level.get(cell, (None,))[0]
                # Ground seen from its own height is not disproved by a view from another.
                if height is not None and (symbol == "#" and height > y+1 or symbol == "v" and height < y-1
                                           or symbol == "?" and height != y):
                    continue
                self.level.pop(cell, None)
                self.marks[cell] = symbol, y

    def enter(self, cell, height, plants):
        """Return height, cost and certainty for walking into a column, or None."""
        if cell in self.level:
            top, grown = self.level[cell]
            # Climbing and dropping need clear feet at both ends.
            if abs(top-height) > 1 or top != height and (grown or plants):
                return None
            return top, 1 + (top != height), True
        if cell not in self.marks:
            return height, 1.5, False
        symbol, seen = self.marks[cell]
        # A wall from below may be ground from above. Fluids and hazards never are.
        if symbol == "#" and height > seen or symbol == "v" and height < seen or symbol == "?" and height != seen:
            return height, 3, False
        return None

    def path(self, start, goal, near, reach):
        """Cheapest path to within reach of the goal, and the marks that stood in the way."""
        x, y, z = start
        gx, gy, gz = goal
        origin = (x, z), y
        queue, cost, parent, met = [(0, 0, origin)], {origin: 0}, {origin: None}, set()
        while queue:
            _, spent, node = heapq.heappop(queue)
            if spent != cost[node]:
                continue
            cell, height = node
            known = cell in self.level and self.level[cell][0] == height
            if (hypot(cell[0]+.5-gx, cell[1]+.5-gz) <= near and cell != (floor(gx), floor(gz))
                    and (not known or abs(height-gy) <= STEP)):
                path = []
                while node:
                    path.append(node)
                    node = parent[node]
                return path[::-1], met
            for dx, dz in DIRECTIONS.values():
                side = cell[0]+dx, cell[1]+dz
                if (cell, side) in self.refused or max(abs(side[0]-x), abs(side[1]-z)) > reach:
                    continue
                step = self.enter(side, height, self.level.get(cell, (0, False))[1])
                if step is None:
                    met.add(self.marks.get(side, ("#",))[0])
                    continue
                target, total = (side, step[0]), spent+step[1]
                if total < cost.get(target, float("inf")):
                    cost[target], parent[target] = total, node
                    heapq.heappush(queue, (total + max(0, hypot(side[0]+.5-gx, side[1]+.5-gz)-near), total, target))
        return None, met


def leg(ground, start, path, steps, health):
    """Action, plan and cells for the known part of a path, up to the first height change. None if unknown."""
    x, y, z = start
    cells = [(x, z)]
    for cell, height in path[1:steps+1]:
        if ground.level.get(cell, (None,))[0] != height:
            break
        if height != y:
            if len(cells) == 1:
                way = next(name for name, delta in DIRECTIONS.items() if delta == (cell[0]-x, cell[1]-z))
                return ("up" if height > y else "down"), dict(
                    direction=way, start=[x, y, z], minimumHealth=health, daylightOnly=True), [(x, z), cell]
            break
        cells.append(cell)
    if len(cells) == 1:
        return None
    return "navigate", dict(path=cells, y=y, extended=True, minimumHealth=health, daylightOnly=True), cells


class ComeHere:
    """Survey, walk the known part of the best route, repeat. Every leg is checked live by the adapter."""
    def __init__(self, command, attend, say, knowledge=None, *, goal=None, within=None, near=None, legs=None, food=False):
        self.knowledge = knowledge or DEFAULT
        self.rules = self.knowledge.policy["requests"]["come"]
        self.rules = dict(self.rules, **{k: v for k, v in dict(range=within, near=near, legs=legs).items() if v})
        self.food = food  # A walk to food is allowed while very hungry.
        self.command, self.attend, self.say = command, attend, say
        # The middle of a fixed block to stand beside. Without one, follow the owner.
        self.goal = goal and (goal[0]+.5, goal[1], goal[2]+.5)
        self.ground = Ground()
        self.move = None
        self.legs = self.refusals = 0
        self.near = self.announced = False
        self.reason = "blocked"
        actions = frozenset({"survey", "navigate", "up", "down"})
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
        if hypot(speaker[0]-x, speaker[2]-z) <= self.rules["near"] and abs(speaker[1]-y) <= STEP:
            self.near = True
            return f"Arrived at {tuple(floor(n) for n in here)}"
        if self.legs >= self.rules["legs"]:
            raise TaskBlocked("Travel budget reached", "tired")
        chunk = result.get("chunkSurvey")
        if chunk:
            self.ground.record(chunk["rows"], *chunk["origin"])
        self.ground.observe(sample)
        start = tuple(sample["center"])
        # Aim inside the limit, so stopping a little short still counts.
        path, met = self.ground.path(start, speaker, self.rules["near"]-.25, self.rules["range"]+16)
        if path is None:
            raise TaskBlocked("No safe route", "water" if "~" in met else "blocked")
        if not self.announced:
            self.announced = True
            await self.say("coming")
        self.move = leg(self.ground, start, path, self.rules["leg_steps"], ready["state"]["health"])
        if self.move is None:
            raise TaskBlocked("No known ground to walk on", "blocked")
        return f"Next: {self.move[0]} toward the owner"

    async def walk(self):
        action, plan, cells = self.move
        if self.food:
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
        if passed:
            return f"{action} finished"
        if failure not in SOFT:
            raise RuntimeError(f"{action} stopped ({failure})")
        self.refusals += 1
        if self.refusals >= self.rules["refusals"]:
            raise TaskBlocked("Too many refused routes", "blocked")
        done = min(result.get("completed") or 0, len(cells)-2)
        self.ground.refused.add((cells[done], cells[done+1]))
        return f"{action} refused ({failure}). Trying another way"
