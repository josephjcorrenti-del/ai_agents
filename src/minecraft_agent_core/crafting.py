"""Bounded inventory crafting. Reconcile each mutation before planning another."""
from ai_agent_core.task_core import Task, TaskBlocked, TaskRun
from minecraft_interface.inventory import totals
from minecraft_knowledge.vanilla import PLANK_RECIPES, TABLE_PLANKS, POLICY, RECIPES
from .approach import Approach, approach_path
from .production import production
from .wood_search import WoodSearch
from .explore import Explore
from .gather import Gather
from .recall import Sighting


def next_recipe(stock, quantity=1):
    """Return (ingredient, units, product, yield) for one inventory craft."""
    if stock.get("crafting_table", 0) >= quantity:
        return None
    for product, _ in PLANK_RECIPES.values():
        if stock.get(product, 0) >= TABLE_PLANKS:
            return product, TABLE_PLANKS, "crafting_table", 1
    for raw, (product, batch) in PLANK_RECIPES.items():
        if stock.get(raw, 0) and stock.get(product, 0) + batch * stock[raw] >= TABLE_PLANKS:
            return raw, 1, product, batch
    if sum(stock.get(p, 0) for p, _ in PLANK_RECIPES.values()) >= TABLE_PLANKS:
        raise TaskBlocked("Mixed planks require a matching stack in this adapter")
    return "oak_log", 1, "oak_planks", 4


class CraftOrder:
    def __init__(self, command, memory, quantity=1, product="crafting_table", facilities=list, search=None, excavation_depth=0):
        self.search = search or WoodSearch()
        self.alternatives = 0
        self.stone_searches = 0
        self.excavation_depth = excavation_depth
        self.excavations = 0
        self.recoveries = 0
        if type(quantity) is not int or not 1 <= quantity <= POLICY["objective_max"]:
            raise ValueError("Craft target must be 1 to 4")
        if product not in RECIPES:
            raise ValueError("Unsupported craft")
        self.product, self.facilities = product, facilities
        self.station = None
        self.searches = 0
        self.quantity = quantity
        self.command, self.memory = command, memory
        self.phase = "inspect"
        self.stock = self.expected = self.health = self.target = None
        self.done = False
        self.actions = frozenset({"inspect", "craft", "place", "resources", "navigate", "up",
                                  "down", "harvest", "confirm-harvest"})
        if excavation_depth:
            self.actions |= {"excavate"}
        self.run = TaskRun(Task(f"Have at least {quantity} {product} in inventory",
                                self.actions, POLICY["task_base"] + POLICY["task_per_item"] * quantity))

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.done, capabilities=self.actions)

    async def checked(self, action, plan):
        if action == "resources":
            plan = dict(plan or {}, sweep=True)
        passed, events = await self.command(action, plan)
        if not passed:
            reason = events[-1]["result"].get("failure") if events else None
            if reason in ("daylight-required", "recipe-unavailable", "craft-blocked",
                          "placement-blocked", "station-changed"):
                raise TaskBlocked(reason)
            raise RuntimeError(f"{action} unconfirmed ({reason}). Inspect before retrying")
        ready = events[1]
        state = ready["state"]
        if (ready["dimension"] != "overworld" or state["health"] <= 0 or
                (self.health is not None and state["health"] < self.health)):
            raise RuntimeError("Health or dimension changed")
        if action == "resources" and totals(state["inventory"]) != self.stock:
            raise TaskBlocked("Inventory changed while scouting. Recheck before harvesting")
        self.health = state["health"]
        return passed, events

    def detect(self, scan):
        center = tuple(scan["survey"]["center"])
        options = self.search.candidates(scan, self.stock)
        if not options:
            return []
        _, position, log, self.branch_path = options[0]
        self.target = Sighting(log["name"], position, center, "live")
        return [log]

    def start_search(self):
        self.target = None
        self.phase = "search"
        self.child = Explore(self.checked, self.memory, detect=self.detect, search=self.search, limit=POLICY["wood_legs"])

    def gather(self):
        self.phase = "gather"
        self.child = Gather(self.checked, self.target.name, 1, self.target.position)

    async def step(self):
        if self.phase == "inspect":
            pick = self.product in ("wooden_pickaxe", "stone_pickaxe")
            _, events = await self.checked("inspect", dict(facilities=self.facilities()) if pick else None)
            result = events[-1]["result"]
            self.stock = totals(events[1]["state"]["inventory"])
            if self.expected is not None and self.stock != self.expected:
                raise RuntimeError("Inventory changed on reconnect. No further crafting")
            held = self.stock.get(self.product, 0)
            if held >= self.quantity:
                self.done = True
                return f"Verified {held}/{self.quantity} {self.product} in inventory"
            if self.excavation_depth and result.get("recoveryAvailable") and self.product != "stone_pickaxe":
                self.phase = "recover"
                return "Verified staircase exit available; recover before further production"
            self.recovery_available = bool(result.get("recoveryAvailable"))
            table = result.get("table")
            if self.station and (not table or table["position"] != self.station or not table["reachable"]):
                raise TaskBlocked("Expected table unavailable. No replacement placed")
            if pick and result.get("daylight") is not True:
                raise TaskBlocked("Daylight required for tool production")
            if self.product == "crafting_table":
                next_recipe(self.stock, self.quantity)  # Preserve mixed-stack guard.
            step = production(self.stock, self.product, self.quantity, bool(table))[0]
            if step.action == "gather":
                if step.product == "cobblestone":
                    self.phase = "mine"
                    self.child = Gather(self.checked, step.product, 1)
                    return "Need cobblestone. Checking exposed stone and available pickaxes"
                if self.searches >= (self.quantity + POLICY["wood_extra_searches"] if pick else POLICY["table_searches"]):
                    raise TaskBlocked("Wood search budget reached")
                self.searches += 1
                self.start_search()
                return "Need a log. Comparing accessible wood and search routes"
            if step.station and table and not table["reachable"]:
                points = approach_path(result["survey"], table["position"])
                if len(points) < 2 or len({p[1] for p in points}) != 1:
                    raise TaskBlocked("No level approach to existing table")
                self.station = table["position"]
                self.expected = self.stock
                self.phase = "navigate"
                self.plan = dict(path=[(x,z) for x,_,z in points], start=points[0],
                                 y=points[0][1], daylightOnly=True, minimumHealth=self.health)
                return f"Approach existing table at {self.station}"
            self.expected = step.apply(self.stock)
            self.plan = dict(before=self.stock, after=self.expected, minimumHealth=self.health)
            self.phase = step.action
            if step.action == "place":
                if not result.get("spot"):
                    if self.excavation_depth and self.recovery_available:
                        self.phase = "recover"
                        self.expected = self.stock
                        return "No safe table site; recover to open terrain"
                    raise TaskBlocked("No open level site for a table")
                self.station = self.plan["position"] = result["spot"]
                return f"Place one crafting table at {self.station}"
            raw, used = step.inputs[0]
            self.plan.update(ingredient=raw, used=used, product=step.product, made=step.made)
            if step.station:
                self.plan["station"] = table["position"]
            return f"Plan {step.inputs} into {step.made} {step.product}"
        if self.phase in ("place", "navigate"):
            await self.checked(self.phase, self.plan)
            self.phase = "inspect"
            return "Reconnecting to verify table and inventory"
        if self.phase == "craft":
            await self.checked("craft", self.plan)
            self.phase = "inspect"
            return "Craft completed. Reconnecting to verify inventory"

        if self.phase == "branch":
            await self.checked("navigate", self.plan)
            self.gather()
            return "Reached pickup column. Rechecking overhead log"
        if self.phase == "recover":
            if self.recoveries >= POLICY["recovery_attempts"]:
                raise TaskBlocked("Recovery budget exhausted")
            self.recoveries += 1
            _, events = await self.checked("excavate", dict(recover=True, maxDepth=self.excavation_depth, quantity=max(0, dict(RECIPES["stone_pickaxe"]["inputs"])["cobblestone"]*self.quantity-self.stock.get("cobblestone",0)) if self.product == "stone_pickaxe" else 0, expectedStock=self.stock, minimumHealth=self.health))
            result = events[-1]["result"]
            self.expected = totals(result["state"]["inventory"])
            if not result["excavation"].get("recovered"):
                raise TaskBlocked(f"Recovery blocked: {result['excavation']['reason']}; inventory reconciled: {self.expected}")
            self.phase = "inspect"
            return "Recovered to open terrain; rechecking inventory"
        if self.phase == "excavate":
            _, events = await self.checked("excavate", dict(maxDepth=self.excavation_depth, quantity=max(1, dict(RECIPES["stone_pickaxe"]["inputs"])["cobblestone"]*self.quantity-self.stock.get("cobblestone",0)), expectedStock=self.stock, minimumHealth=self.health))
            result = events[-1]["result"]
            self.expected = totals(result["state"]["inventory"])
            if result["excavation"].get("recovered") is False:
                self.stock = self.expected
                self.phase = "recover"
                return f"Excavation interrupted: {result['excavation']['reason']}; inventory reconciled: {self.stock}"
            if not result["excavation"]["collected"]:
                if self.excavations >= POLICY["excavation_attempts"]:
                    raise TaskBlocked(f"Excavation budget exhausted: {result['excavation']['reason']}")
                from .stone_search import StoneSearch
                self.child = StoneSearch(self.checked, limit=POLICY["excavation_search_legs"], memory=self.memory, minimum_legs=1)
                self.stock = self.expected
                self.phase = "stone-search"
                return f"Excavation blocked: {result['excavation']['reason']}; exploring another site"
            self.phase = "inspect"
            return f"Excavation returned with {result['excavation']['collected']} cobblestone"
        if self.phase == "stone-search":
            detail = await self.child.step()
            if self.child.finished:
                if not self.child.found:
                    if self.excavation_depth and self.excavations < POLICY["excavation_attempts"]:
                        self.excavations += 1
                        self.phase = "excavate"
                        return "No exposed stone; attempting shallow staircase"
                    raise TaskBlocked("No reachable exposed stone in search budget")
                self.phase = "inspect"
            return detail
        try:
            detail = await self.child.step()
        except TaskBlocked as exc:
            if (self.phase == "mine" and self.child.phase == "resources"
                    and "No safe exposed stone" in str(exc) and self.stone_searches < POLICY["stone_search_attempts"]):
                if self.excavation_depth and getattr(self, "recovery_available", False):
                    self.phase = "recover"
                    return "No local stone; recover before further exploration"
                from .stone_search import StoneSearch
                self.stone_searches += 1
                self.child = StoneSearch(self.checked, limit=POLICY["excavation_search_legs"] if self.excavation_depth else POLICY["stone_legs"], memory=self.memory)
                self.phase = "stone-search"
                return "Searching beyond local stone survey"
            if (self.phase != "gather" or self.child.phase != "resources" or
                    self.alternatives >= POLICY["wood_alternatives"] or str(exc) not in (
                        "Overhead pickup column unavailable",
                        "Need exactly one adjacent matching trunk with a visible harvestable log")):
                raise
            self.alternatives += 1
            self.search.rejected.add(self.target.position)
            self.start_search()
            return f"{exc}. Reconsidering other sources before any cut"
        if self.phase == "search" and self.child.finished:
            if not self.target:
                raise TaskBlocked(self.child.report)
            if self.branch_path:
                if len(self.branch_path) == 1:
                    self.gather()
                else:
                    self.phase = "branch"
                    self.plan = dict(path=self.branch_path, y=self.target.viewpoint[1],
                                     daylightOnly=True, minimumHealth=self.health)
                return f"Check overhead {self.target.name} at {self.target.position}"
            self.phase = "approach"
            self.child = Approach(self.checked, lambda: self.target)
        elif self.phase == "approach" and self.child.done:
            self.gather()
        elif self.phase == "mine" and self.child.collected:
            self.expected = dict(self.stock, cobblestone=self.stock.get("cobblestone", 0)+1)
            self.phase = "inspect"
        elif self.phase == "gather":
            if self.child.phase == "harvest":
                self.child.target["expectedStock"] = self.stock
                x, y, z = self.target.position
                offset = 0 if self.branch_path or self.child.target.get("remnant") else 2 if self.child.target.get("upper") else 1
                if self.child.target["target"] != [x, y + offset, z]:
                    raise TaskBlocked("Wood target changed before harvest")
            if self.child.collected:
                self.expected = self.stock.copy()
                self.expected[self.target.name] = self.stock.get(self.target.name, 0) + 1
                self.phase = "inspect"
        return detail


CraftTable = CraftOrder  # Existing table-order callers.
