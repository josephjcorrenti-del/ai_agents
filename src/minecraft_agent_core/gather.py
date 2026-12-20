"""One explicitly requested block. Never retry a dig."""
from ai_agent_core.task_core import Task, TaskBlocked, TaskRun
from minecraft_interface.plan import route
from minecraft_interface.resources import approaches, count


class Gather:
    def __init__(self, command):
        self.command = command
        self.phase = "resources"
        self.plan = None
        self.done = False
        self.run = TaskRun(Task("Gather one red sand", frozenset(
            {"resources", "navigate", "harvest", "confirm-harvest"}), 4))

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.done, capabilities={
            "resources", "navigate", "harvest", "confirm-harvest"})

    async def step(self):
        action = self.phase
        passed, events = await self.command(action, self.plan)
        result = events[-1]["result"]
        if not passed:
            raise RuntimeError(result.get("failure", "Harvest verification failed"))
        ready = events[1]
        if ready["dimension"] != "overworld":
            raise RuntimeError("Wrong dimension")
        if action == "resources":
            choice = next((c for c in approaches(result) if c["name"] == "red_sand"), None)
            if not choice:
                raise RuntimeError("No raised red sand with a level approach")
            state = ready["state"]
            self.target = dict(target=choice["position"], approach=choice["approach"],
                               minimumHealth=state["health"], before=count(state))
            if choice["steps"]:
                self.plan = dict(path=route(result["survey"], choice["approach"]),
                                 y=choice["position"][1], minimumHealth=state["health"])
                self.phase = "navigate"
            else:
                self.phase, self.plan = "harvest", self.target
            return f"Selected {choice['position']} via {choice['approach']}"
        if action == "navigate":
            self.phase, self.plan = "harvest", self.target
            return "Reached approach"
        if action == "harvest":
            self.phase = "confirm-harvest"
            return "Inventory increased. Checking again after reconnecting"
        self.done = True
        return "Confirmed target removal and one additional red sand"


def oak_target(scan):
    """Require an unambiguous adjacent trunk and two visible upper blocks."""
    x, y, z = scan["survey"]["center"]
    wood = {tuple(h["position"]) for h in scan["vision"]["hits"] if h["name"] == "oak_log"}
    options = []
    for log in scan["logs"]:
        a, b, c = log["position"]
        if (log["name"] == "oak_log" and b == y and abs(a-x) + abs(c-z) == 1
                and {(a, y+1, c), (a, y+2, c)} <= wood):
            options.append([a, y+1, c])
    if len(options) != 1:
        raise TaskBlocked("Need exactly one adjacent oak trunk with two visible upper logs")
    return options[0]


class GatherOak:
    def __init__(self, command):
        self.command = command
        self.phase = "resources"
        self.plan = None
        self.done = False
        self.run = TaskRun(Task("Gather one adjacent oak log",
                                frozenset({"resources", "harvest", "confirm-harvest"}), 3))

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.done,
                                      capabilities={"resources", "harvest", "confirm-harvest"})

    async def step(self):
        from minecraft_interface.inventory import totals
        from .supplies import table_readiness

        passed, events = await self.command(self.phase, self.plan)
        if not passed:
            reason = events[-1]["result"].get("failure") if events else None
            if reason == "daylight-required":
                raise TaskBlocked("Daylight required before digging")
            raise RuntimeError(f"{self.phase}: {reason}. Inspect before any further dig")
        ready, result = events[1], events[-1]["result"]
        state = ready["state"]
        if ready["dimension"] != "overworld" or state["health"] <= 0:
            raise RuntimeError("Wrong dimension or invalid health")
        if self.phase == "resources":
            if result.get("daylight") is not True:
                raise TaskBlocked("Daylight required before digging")
            target = oak_target(result)
            x, _, z = result["survey"]["center"]
            self.plan = dict(target=target, item="oak_log", approach=[x,z],
                             minimumHealth=state["health"], before=count(state, "oak_log"))
            self.phase = "harvest"
            return f"Selected adjacent oak log {target}"
        if self.phase == "harvest":
            self.phase = "confirm-harvest"
            return "One dig completed. Checking pickup after reconnecting"
        stock = totals(state["inventory"])
        self.done = True
        return "Removal and pickup confirmed. " + table_readiness(stock, {})
