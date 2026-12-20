"""Bounded scouting. Memory ranks destinations, live terrain authorizes travel."""
from pathlib import Path

from ai_agent_core.task_core import Task, TaskRun
from minecraft_interface.plan import route
from minecraft_interface.world_map import rebuild
from .supplies import supported_logs

MAX_LEGS = 2
LEG_STEPS = 5


def remembered_cells(config):
    # The player records the fresh scan before returning control to this task.
    path = Path.home() / ".local/state/ai_agents/sessions.jsonl"
    with path.open(encoding="utf-8") as log:
        level, center, *_ = rebuild(log, config, "overworld")
    return center, set(level.terrain)


def footprint(x, z):
    return {(x + dx, z + dz) for dx in range(-5, 6) for dz in range(-5, 6)}


def next_route(sample, seen):
    """Maximize new survey coverage, breaking ties by path length then X/Z."""
    x, _, z = sample["center"]
    known = seen | footprint(x, z)
    options = []
    for goal in footprint(x, z):
        if abs(goal[0] - x) + abs(goal[1] - z) > LEG_STEPS:
            continue
        gain = len(footprint(*goal) - known)
        if not gain:
            continue
        try:
            path = route(sample, goal)
        except ValueError:
            continue
        if len(path) <= LEG_STEPS + 1:
            options.append((-gain, len(path), goal, path))
    return min(options)[-1] if options else None


class Explore:
    def __init__(self, command, memory, detect=supported_logs):
        self.command = command
        self.memory = memory
        self.detect = detect
        self.plan = None
        self.expected = None
        self.health = None
        self.legs = 0
        self.report = None
        self.run = TaskRun(Task("Report local log sightings within two travel legs",
                                frozenset({"resources", "navigate"}), 2 * MAX_LEGS + 1))

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.report is not None,
                                      capabilities={"resources", "navigate"})

    async def step(self):
        action = "navigate" if self.plan else "resources"
        passed, events = await self.command(action, self.plan)
        if not passed:
            raise RuntimeError(f"{action} failed. No further travel")
        ready, result = events[1], events[-1]["result"]
        if ready["dimension"] != "overworld":
            raise RuntimeError("Wrong dimension")
        health = ready["state"]["health"]
        if health <= 0 or (self.health is not None and health < self.health):
            raise RuntimeError("Health dropped")
        self.health = health
        if self.plan:
            if result["state"]["health"] < health:
                raise RuntimeError("Health dropped during travel")
            x, z = self.plan["path"][-1]
            self.expected = (x, self.plan["y"], z)
            self.legs += 1
            self.plan = None
            return f"Travel leg {self.legs} finished. Checking arrival on reconnect"

        sample = result["survey"]
        center = tuple(sample["center"])
        if self.expected and center != self.expected:
            raise RuntimeError("Arrival mismatch")
        hits = self.detect(result)
        if hits:
            self.report = f"Observed {hits[0]['name']} at {hits[0]['position']}. Origin and reach unverified"
        elif self.legs >= MAX_LEGS:
            self.report = "No supported log observed. Travel budget reached"
        else:
            origin, seen = self.memory()
            if origin != center:
                raise RuntimeError("Memory and live position disagree")
            path = next_route(sample, seen)
            if path:
                self.plan = dict(path=path, y=center[1], minimumHealth=health)
                return f"Scanned {center}. Selected {path[-1]} in {len(path)-1} steps"
            self.report = "No supported log observed. No level route to new coverage"
        return self.report
