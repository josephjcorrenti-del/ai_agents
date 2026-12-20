"""Bounded scouting. Memory ranks destinations, live terrain authorizes travel."""
from pathlib import Path

from ai_agent_core.task_core import Task, TaskBlocked, TaskRun
from minecraft_interface.plan import route
from minecraft_interface.world_map import rebuild
from .supplies import supported_logs
from .recall import visible_trunk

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


def clue_score(sample, clues, goal):
    """Reward getting closer to nearby elevated wood, then foliage."""
    x, y, z = sample["center"]
    best = 0
    for clue in clues:
        name = clue["name"]
        a, b, c = clue["position"]
        if (any(type(n) is not int for n in (a, b, c)) or
                not -14 <= b-y <= 16 or max(abs(a-x), abs(c-z)) > 25):
            continue
        weight = 2 if name.endswith("_log") else 1 if name.endswith("_leaves") else 0
        closer = abs(a-x) + abs(c-z) - abs(a-goal[0]) - abs(c-goal[1])
        best = max(best, weight * closer)
    return best


def next_route(sample, seen, clues=()):
    """Prefer canopy clues among routes that reveal new terrain."""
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
            options.append((-clue_score(sample, clues, goal), -gain, len(path), goal, path))
    return min(options)[-1] if options else None


class Explore:
    def __init__(self, command, memory, detect=supported_logs, *, round_trip=False):
        self.command = command
        self.memory = memory
        self.detect = detect
        self.plan = None
        self.expected = None
        self.health = None
        self.legs = 0
        self.home = None
        self.return_paths = []
        self.round_trip = round_trip
        self.return_index = 0
        self.finished = False
        self.report = None
        objective = "Report local log sightings"
        budget = 2 * MAX_LEGS + 1
        if round_trip:
            objective += " and return to the starting block"
            budget += 2 * MAX_LEGS
        self.run = TaskRun(Task(objective, frozenset({"resources", "navigate"}), budget))

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.finished,
                                      capabilities={"resources", "navigate"})

    async def step(self):
        action = "navigate" if self.plan else "resources"
        passed, events = await self.command(action, self.plan)
        if not passed and events and events[-1].get("result", {}).get("failure") == "daylight-required":
            raise TaskBlocked("Daylight changed before departure. No movement started")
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
            if self.report is not None:
                self.plan = None
                self.return_index += 1
                return "Return leg finished. Checking arrival on reconnect"
            self.return_paths.insert(0, self.plan["path"][::-1])
            self.legs += 1
            self.plan = None
            return f"Travel leg {self.legs} finished. Checking arrival on reconnect"

        sample = result["survey"]
        center = tuple(sample["center"])
        if self.expected and center != self.expected:
            raise RuntimeError("Arrival mismatch")
        if self.home is None:
            self.home = center
        if self.report is not None:
            return self.prepare_return(center)
        view = result.get("vision")
        if not view:
            raise RuntimeError("Missing camera heading")
        if view:
            # Local block data verifies a visible target, never reveals one behind us.
            visible = {(h["name"], tuple(h["position"])) for h in view["hits"]}
            result = dict(result, logs=[h for h in result["logs"]
                          if visible_trunk(h, visible)])
        hits = self.detect(result)
        if hits:
            self.report = f"Observed {hits[0]['name']} at {hits[0]['position']}. Origin and reach unverified"
        elif self.legs >= MAX_LEGS:
            self.report = "No supported log observed. Travel budget reached"
        else:
            origin, seen = self.memory()
            if origin != center:
                raise RuntimeError("Memory and live position disagree")
            clues = view["hits"]
            path = next_route(sample, seen, clues)
            if path:
                if result.get("daylight") is not True:
                    raise TaskBlocked("Daylight unconfirmed. No outbound movement")
                self.plan = dict(path=path, y=center[1], minimumHealth=health, daylightOnly=True)
                reason = "canopy clue" if clue_score(sample, clues, path[-1]) else "new coverage"
                return f"Scanned {center}. Selected {path[-1]} in {len(path)-1} steps for {reason}"
            self.report = "No supported log observed. No level route to new coverage"
        if self.round_trip:
            return self.report + ". " + self.prepare_return(center)
        self.finished = True
        return self.report

    def prepare_return(self, center):
        """Replay only completed legs. The adapter preflights each reversed path."""
        if self.return_index == len(self.return_paths):
            if center != self.home:
                raise RuntimeError("Return ended away from home")
            self.finished = True
            return f"Confirmed starting block {center}"
        path = self.return_paths[self.return_index]
        if center != (path[0][0], self.home[1], path[0][1]):
            raise RuntimeError("Return start mismatch")
        self.plan = dict(path=path, y=center[1], minimumHealth=self.health)
        return f"Checking return path to {path[-1]}"
