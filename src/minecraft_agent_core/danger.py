"""Get away from hostile mobs over known ground, and fight only when there is no way out."""
from collections import deque
from math import hypot

from ai_agent_core.task_core import Task, TaskRun
from minecraft_interface.inventory import totals
from minecraft_interface.player import DIRECTIONS
from .come import SOFT, Ground, leg

ACTIONS = frozenset({"survey", "navigate", "up", "down", "fight"})


def gap(cell, threats):
    return min(hypot(cell[0]+.5-t["position"][0], cell[1]+.5-t["position"][2]) for t in threats)


def refuge(ground, start, threats, owner, rules):
    """The best path of known cells away from every threat, or None when no step helps."""
    x, y, z = start
    origin = (x, z), y
    parent, queue, best = {origin: None}, deque([(origin, 0)]), None
    now = gap((x, z), threats)
    top = now + rules["gain"]
    while queue:
        node, steps = queue.popleft()
        cell, height = node
        away = gap(cell, threats)
        if steps and away >= now + rules["gain"]:
            home = hypot(cell[0]+.5-owner[0], cell[1]+.5-owner[2]) if owner else 0
            value = away - rules["owner_weight"]*home - rules["step_weight"]*steps
            if best is None or value > best[0]:
                best = value, node
        if steps == rules["steps"]:
            continue
        for dx, dz in DIRECTIONS.values():
            side = cell[0]+dx, cell[1]+dz
            entry = ground.enter(side, height, ground.level.get(cell, (0, False))[1])
            # Never walk past a threat, and never on unseen ground.
            if (entry is None or not entry[2] or (cell, side) in ground.refused
                    or gap(side, threats) < min(now, top) - 1):
                continue
            following = side, entry[0]
            if following not in parent:
                parent[following] = node
                queue.append((following, steps+1))
    if best is None:
        return None
    path, node = [], best[1]
    while node:
        path.append(node)
        node = parent[node]
    return path[::-1]


def weapon(stock, weapons):
    """The carried item with the most damage over time."""
    held = [name for name in weapons if stock.get(name)]
    return max(held, key=lambda n: (weapons[n]["damage"]/max(10, weapons[n]["cooldown"]), n), default=None)


class Escape:
    """Survey, run, repeat until nothing hostile is near. `leave` is set when signing out is the only way."""
    def __init__(self, command, knowledge, moves=0):
        self.command, self.rules, self.weapons = command, knowledge.policy["danger"], knowledge.mechanics["weapons"]
        self.ground = Ground()
        self.leave = self.safe = False
        self.moves = moves  # Includes earlier escapes from what may be the same mob.
        self.run = TaskRun(Task("Get away from danger", ACTIONS, self.rules["legs"]+2))

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.safe or self.leave, capabilities=ACTIONS)

    async def step(self):
        passed, events = await self.command("survey", dict(danger=True))
        if not passed:
            raise RuntimeError("survey stopped")
        result, state = events[-1]["result"], events[1]["state"]
        threats = result.get("threats") or []
        if not threats:
            self.safe = True
            return "Nothing hostile nearby"
        near = threats[0]
        if state["health"] <= self.rules["leave_below"] and near["distance"] <= self.rules["leave_range"]:
            self.leave = True
            return "Badly hurt with danger close by"
        if chunk := result.get("chunkSurvey"):
            self.ground.record(chunk["rows"], *chunk["origin"])
        self.ground.observe(result["survey"])
        start = tuple(result["survey"]["center"])
        owner = (result.get("speaker") or {}).get("position")
        # Running does not help against something that keeps up. One at a time, it can be fought.
        chased = (self.moves >= self.rules["chase"] and near["name"] in self.rules["fight"]
                  and near["distance"] <= 5 and sum(t["distance"] <= 8 for t in threats) == 1)
        path = None if chased else refuge(self.ground, start, threats, owner, self.rules)
        move = path and leg(self.ground, start, path, self.rules["steps"], state["health"])
        if move:
            action, plan, cells = move
            plan.pop("daylightOnly")
            passed, events = await self.command(action, dict(plan, danger=True))
            failure = events[-1]["result"].get("failure")
            if passed:
                self.moves += 1
                return f"Moved away from a {near['name']}"
            if failure not in SOFT | {"health-dropped"}:
                raise RuntimeError(f"{action} stopped ({failure})")
            if failure != "health-dropped":
                done = min(events[-1]["result"].get("completed") or 0, len(cells)-2)
                self.ground.refused.add((cells[done], cells[done+1]))
            if near["distance"] > 4:
                return f"{action} refused ({failure})"
        # Cornered, or the way out just failed with the mob right here.
        passed, events = await self.command("fight", dict(
            danger=True, foes=self.rules["fight"], weapon=weapon(totals(state["inventory"]), self.weapons),
            retreat=self.rules["leave_below"]))
        if not passed:
            raise RuntimeError(f"fight stopped ({events[-1]['result'].get('failure')})")
        return f"{'Chased' if chased else 'Cornered'} by a {near['name']}. Landed {events[-1]['result']['fought']['hits']} hits"
