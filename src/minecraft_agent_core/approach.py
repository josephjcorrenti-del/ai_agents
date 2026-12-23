"""Reach an adjacent block with at most one elevation change. Never dig."""
from itertools import product

from ai_agent_core.task_core import Task, TaskBlocked, TaskRun
from minecraft_interface.observations import block
from minecraft_interface.plan import route
from minecraft_interface.player import DIRECTIONS
from minecraft_knowledge.vanilla import DEFAULT
from .recall import visible_logs


def approach_path(sample, target):
    """Return XYZ waypoints, allowing only one checked climb or descent."""
    x, y, z = sample["center"]
    a, b, c = target
    choices = []
    # An equally short route over a ledge must not hide a level one, so plan both.
    for (dx, dz), elevation in product(DIRECTIONS.values(), (False, True)):
        try:
            path = route(sample, (a + dx, c + dz), elevation=elevation)
        except ValueError:
            continue
        if len(path) > 11 or (a, c) in path:
            continue
        points = []
        for u, v in path:
            symbol = sample["rows"][v-z+5][u-x+5]
            points.append((u, y + {"-": -1, "+": 1}.get(symbol, 0), v))
        changes = sum(p[1] != q[1] for p, q in zip(points, points[1:]))
        if changes <= 1 and points[0][1] == y and abs(points[-1][1]-b) <= 1:
            # Trunks are cut from their own level, so a nearer ledge comes second.
            choices.append((points[-1][1] != b, len(path), changes, points))
    if not choices:
        raise TaskBlocked("No adjacent approach within ten steps and one height change")
    return min(choices)[-1]


def segments(points):
    i = 0
    while i + 1 < len(points):
        x, y, z = points[i]
        a, b, c = points[i+1]
        if y != b:
            direction = next(k for k, delta in DIRECTIONS.items() if delta == (a-x, c-z))
            yield ("up" if b > y else "down"), dict(direction=direction, start=points[i]), points[i+1]
            i += 1
        else:
            start = points[i]
            path = [(x, z)]
            while i + 1 < len(points) and points[i+1][1] == y:
                i += 1
                path.append((points[i][0], points[i][2]))
            yield "navigate", dict(path=path, y=y, start=start), points[i]


class Approach:
    def __init__(self, command, memory, knowledge=None):
        self.knowledge = knowledge or DEFAULT
        self.command = command
        self.memory = memory
        self.target = None
        self.queue = []
        self.expected = None
        self.health = None
        self.done = False
        self.run = TaskRun(Task("Stand beside a remembered log and confirm it",
                                frozenset({"resources", "navigate", "up", "down"}), 5))

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.done,
                                      capabilities={"resources", "navigate", "up", "down"})

    async def step(self):
        if not self.target:
            self.target = self.memory()
        moving = bool(self.queue)
        if moving:
            action, plan, destination = self.queue.pop(0)
            plan.update(daylightOnly=True, minimumHealth=self.health)
        else:
            action, plan = "resources", {}
            if self.expected:
                plan["stand"] = self.expected
        plan.update(logPosition=self.target.position, logName=self.target.name)
        passed, events = await self.command(action, plan)
        if not passed:
            reason = events[-1]["result"].get("failure") if events else None
            if reason == "daylight-required":
                raise TaskBlocked("Daylight required before movement")
            raise RuntimeError(f"Approach stopped during {action}: {reason}")
        ready, result = events[1], events[-1]["result"]
        health = ready["state"]["health"]
        if ready["dimension"] != "overworld" or health <= 0 or (
                self.health is not None and health < self.health):
            raise RuntimeError("Health or dimension changed")
        self.health = health
        if moving:
            state = result["state"]
            if block(state["position"]) != destination or state["health"] < health:
                raise RuntimeError("Unexpected landing or damage")
            self.expected = destination
            return f"{action} reached {destination}"
        center = tuple(result["survey"]["center"])
        if self.expected:
            if center != self.expected or result.get("confirmedLog") is not True:
                raise RuntimeError("Adjacent position or log unconfirmed")
            self.done = True
            return f"Confirmed {self.target.name} at {self.target.position} beside {center}"
        if (self.target.name, self.target.position) not in visible_logs(result, self.knowledge):
            raise TaskBlocked("Remembered log must be visible in the local square")
        points = approach_path(result["survey"], self.target.position)
        if len(points) > 1 and result.get("daylight") is not True:
            raise TaskBlocked("Daylight required before movement")
        self.expected = center
        self.queue = list(segments(points))
        return f"Planned {len(points)-1} steps to {points[-1]}"
