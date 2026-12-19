"""One explicitly requested red sand block. Never retry a dig."""
from ai_agent_core.task_core import Task, TaskRun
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
