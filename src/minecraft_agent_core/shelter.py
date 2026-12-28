"""Close oneself in for the night: behind blocks on level ground, or without blocks in a hole."""
from collections import deque

from ai_agent_core.task_core import Task, TaskBlocked, TaskRun
from .routes import DIRECTIONS
from .come import SOFT, Ground, leg

ACTIONS = frozenset({"survey", "navigate", "up", "down", "burrow"})


def route(ground, start, goals, limit):
    """Shortest path over known cells to any goal cell on the starting level."""
    x, y, z = start
    origin = (x, z), y
    parent, queue = {origin: None}, deque([(origin, 0)])
    while queue:
        node, steps = queue.popleft()
        if node[0] in goals and node[1] == y:
            path = []
            while node:
                path.append(node)
                node = parent[node]
            return path[::-1]
        if steps == limit:
            continue
        for dx, dz in DIRECTIONS.values():
            side = node[0][0]+dx, node[0][1]+dz
            entry = ground.enter(side, node[1], ground.level.get(node[0], (0, False))[1])
            if entry and entry[2] and (node[0], side) not in ground.refused and (side, entry[0]) not in parent:
                parent[side, entry[0]] = node
                queue.append(((side, entry[0]), steps+1))
    return None


class Shelter:
    def __init__(self, command, knowledge):
        self.command, self.rules = command, knowledge.policy["shelter"]
        self.ground, self.spoiled, self.hidden = Ground(), set(), False
        self.shell = []  # Blocks he placed around himself.
        self.run = TaskRun(Task("Close myself in for the night", ACTIONS, self.rules["attempts"]+2))

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.hidden, capabilities=ACTIONS)

    async def step(self):
        passed, events = await self.command("survey", None)
        if not passed:
            raise RuntimeError("survey stopped")
        result = events[-1]["result"]
        self.ground.observe(result["survey"])
        start = tuple(result["survey"]["center"])
        here = start[0], start[2]
        # Digging leaves a shaft and steps behind, so it is only for when he has no blocks or no place for them.
        huts = {tuple(p) for p in result.get("huts") or []} - self.spoiled
        spots = huts or {tuple(p) for p in result.get("spots") or []} - self.spoiled
        if here in spots:
            passed, events = await self.command("burrow", dict(shelter=True, hut=True) if huts else dict(shelter=True))
            self.shell += events[-1]["result"].get("shell") or []
            if passed:
                self.hidden = True
                return "Put blocks around himself" if huts else "Dug in and sealed the roof"
            failure = events[-1]["result"].get("failure")
            self.spoiled.add(here)
            if self.shell:
                # Half a shelter is only in the way.
                passed, events = await self.command("emerge", dict(shell=self.shell))
                self.shell = events[-1]["result"].get("shell", self.shell)
                return "Took the blocks away again"
            if failure != "shelter-blocked" or events[-1]["result"]["state"]["position"][1] < start[1]:
                raise RuntimeError(f"burrow stopped ({failure})")
            return "Could not dig here"
        path = route(self.ground, start, spots, self.rules["steps"])
        move = path and leg(self.ground, start, path, 10, events[1]["state"]["health"])
        if not move:
            raise TaskBlocked("No place to shelter nearby")
        action, plan, cells = move
        plan.pop("daylightOnly")
        passed, events = await self.command(action, dict(plan, shelter=True))
        if passed:
            return "Walked to solid ground"
        failure = events[-1]["result"].get("failure")
        if failure not in SOFT:
            raise RuntimeError(f"{action} stopped ({failure})")
        done = min(events[-1]["result"].get("completed") or 0, len(cells)-2)
        self.ground.refused.add((cells[done], cells[done+1]))
        return f"{action} refused ({failure})"
