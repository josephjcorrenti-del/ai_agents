"""Take on a lone mob when the odds are good. Otherwise get away over known ground, and fight only when there is no way out."""
from collections import deque
from math import hypot

from ai_agent_core.task_core import Task, TaskRun
from .inventory import totals
from .routes import DIRECTIONS
from .come import SOFT, Ground, leg

ACTIONS = frozenset({"survey", "navigate", "up", "down", "glide", "fight"})

BLAST = 6  # Closer than this, a creeper decides what to do.


def gap(cell, threats):
    return min(hypot(cell[0]+.5-t["position"][0], cell[1]+.5-t["position"][2]) for t in threats)


def refuge(ground, start, threats, owner, rules, desperate=False):
    """The best path of known cells away from every threat, or None when no step helps.
    When `desperate`, any gain counts and he may pass a threat at arm's length."""
    x, y, z = start
    origin = (x, z), y
    parent, queue, best = {origin: None}, deque([(origin, 0)]), None
    now = gap((x, z), threats)
    gain, close = (.5, min(now-.5, 2)) if desperate else (rules["gain"], None)
    top = now + gain
    while queue:
        node, steps = queue.popleft()
        cell, height = node
        away = gap(cell, threats)
        if steps and away >= now + gain:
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
                    or gap(side, threats) < (min(now, top) - 1 if close is None else close)):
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


def winnable(threats, health, stock, rules, weapons, mobs):
    """Whether to stand and fight: one ordinary mob, good health and a real weapon in the pack."""
    engage = rules["engage"]
    if not threats or sum(t["distance"] <= engage["alone"] for t in threats) != 1 or threats[0]["name"] not in engage["foes"]:
        return False
    if any("explodes" in mobs[t["name"]] for t in threats):
        return False  # It would walk up while he stands and fights.
    held = weapon(stock, weapons)
    # The poison goes on hurting after the fight.
    return health >= max(engage["health"], engage["venom"].get(threats[0]["name"], 0)) and held is not None and weapons[held]["damage"] >= engage["damage"]



def bold(threats, health, worn, stock, rules, weapons):
    """Whether to charge a lone archer. Standing still only gets him shot, and good armour takes most of an arrow."""
    charge, held = rules["charge"], weapon(stock, weapons)
    return (len(threats) == 1 and threats[0]["name"] in charge["foes"] and health >= charge["health"]
            and sum(name.split("_")[0] in charge["armor"] for name in worn) >= charge["pieces"]
            and held is not None and weapons[held]["damage"] >= rules["engage"]["damage"])


class Escape:
    """Survey, fight or run, repeat until nothing hostile is near. `leave` is set when signing out is the only way."""
    def __init__(self, command, knowledge, moves=0, way_out=None):
        self.command, self.rules, self.weapons = command, knowledge.policy["danger"], knowledge.mechanics["weapons"]
        self.mobs = knowledge.mechanics["mobs"]
        self.ground = Ground()
        self.leave = self.safe = False
        self.way_out = way_out  # Tells whether there is a way to run that this map does not show, as in a mine.
        self.handed = False  # Stopped here so that he can take it.
        self.missed = False  # Stood ready for a mob that never came within reach.
        self.moves = moves  # Includes earlier escapes from what may be the same mob.
        self.run = TaskRun(Task("Get away from danger", ACTIONS, self.rules["legs"]+2))

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.safe or self.leave or self.handed, capabilities=ACTIONS)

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
        if not self.missed and winnable(threats, state["health"], totals(state["inventory"]), self.rules, self.weapons, self.mobs):
            hits = await self.fight(state, patience=self.rules["engage"]["patience"], alone=True)
            self.missed = not hits
            return f"Took on a {near['name']}. Landed {hits} hits"
        if self.way_out and self.way_out(threats):
            self.handed = True
            return f"There is a way out from a {near['name']}"
        # Running does not help against something that keeps up. One at a time, it can be fought.
        chased = (self.moves >= self.rules["chase"] and near["name"] in self.rules["fight"]
                  and near["distance"] <= 5 and sum(t["distance"] <= 8 for t in threats) == 1)
        # A creeper this close ends any fight, also one with something nearer.
        explodes = any("explodes" in self.mobs[t["name"]] and t["distance"] <= BLAST for t in threats)
        # Nobody outruns what flies. It has to come down to bite, so he waits for it with his weapon.
        flies = "flies" in self.mobs[near["name"]]
        path = None if chased or flies else refuge(self.ground, start, threats, owner, self.rules)
        if path is None and explodes:
            path = refuge(self.ground, start, threats, owner, self.rules, desperate=True)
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
            if action == "glide" and failure == "server-correction":
                return "Put back by the server. Running on"
            if action == "glide" and failure != "health-dropped" and self.ground.hesitate(plan["path"]):
                return f"Not in one go ({failure}). Step by step"
            if failure != "health-dropped":
                done = min(events[-1]["result"].get("completed") or 0, len(cells)-2)
                self.ground.refused.add((cells[done], cells[done+1]))
            if near["distance"] > 4:
                return f"{action} refused ({failure})"
        # Cornered, or the way out just failed with the mob right here.
        hits = await self.fight(state, **(dict(cornered=True) if explodes else dict(patience=60) if flies else {}))
        return f"{'Chased' if chased else 'Cornered'} by a {near['name']}. Landed {hits} hits"

    async def fight(self, state, **options):
        passed, events = await self.command("fight", dict(
            danger=True, foes=[*self.rules["fight"], *(name for name in self.mobs if options.get("cornered") and "explodes" in self.mobs[name])], weapon=weapon(totals(state["inventory"]), self.weapons),
            retreat=self.rules["leave_below"], **options))
        if not passed:
            raise RuntimeError(f"fight stopped ({events[-1]['result'].get('failure')})")
        return events[-1]["result"]["fought"]["hits"]
