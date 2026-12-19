"""One operator-requested, level-ground travel assignment."""
from datetime import datetime, timezone
from math import dist, floor

from ai_agent_core.task_core import Retryable, Task, TaskRun
from minecraft_interface.plan import detour, route


class TravelStopped(RuntimeError):
    """A terminal condition that must never trigger automatic movement."""


class LiveTravel:
    def __init__(self, goal, command):
        self.goal = goal
        self.command = command
        self.plan = None
        self.phase = "survey"
        self.arrived = False
        self.run = TaskRun(Task(f"Reach {goal}", frozenset({"survey", "navigate", "inspect"}),
                                max_steps=4, max_retries=1))

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.arrived,
                                      capabilities={"survey", "navigate", "inspect"})

    async def step(self):
        action = self.phase
        passed, events = await self.command(action, self.plan if action == "navigate" else None)
        result = events[-1]["result"]
        if not passed:
            if action == "navigate":
                other = detour(self.plan, events, datetime.now(timezone.utc).isoformat())
                if other:
                    self.plan = other
                    raise Retryable("Terrain blocked. One alternate route available.")
            raise TravelStopped(result.get("failure", "Action verification failed"))

        ready = events[1]
        if ready.get("dimension") != "overworld":
            raise TravelStopped("Unexpected dimension")
        state = ready["state"]
        if action == "survey":
            sample = result["survey"]
            self.y = sample["center"][1]
            self.health = state["health"]
            if state["position"][1] != self.y or self.health <= 0:
                raise TravelStopped("Unstable survey position")
            path = route(sample, self.goal)
            if len(path) > 11:
                raise TravelStopped("Route exceeds ten steps")
            self.plan = dict(path=path, y=self.y, minimumHealth=self.health,
                             survey_time=datetime.now(timezone.utc).isoformat())
            self.phase = "navigate" if len(path) > 1 else "inspect"
            return f"Planned {len(path)-1} level steps"
        if action == "navigate":
            if result["state"]["health"] < self.health:
                raise TravelStopped("Health dropped")
            self.phase = "inspect"
            return "Movement finished. Awaiting independent inspection"

        position = state["position"]
        x, z = self.goal
        if state["health"] < self.health or position[1] != self.y:
            raise TravelStopped("Health or elevation changed")
        if (floor(position[0]), floor(position[2])) != self.goal:
            raise TravelStopped("Arrival block mismatch")
        if len(self.plan["path"]) > 1 and dist(position, (x+.5, self.y, z+.5)) > .25:
            raise TravelStopped("Arrival outside tolerance")
        self.arrived = True
        return f"Arrival confirmed at {position}"
