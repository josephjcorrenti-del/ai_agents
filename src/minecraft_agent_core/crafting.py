"""Bounded inventory crafting. Reconcile each mutation before planning another."""
from contextlib import suppress
from math import floor

from ai_agent_core.methods import NoMethod, Strategy
from ai_agent_core.task_core import Task, TaskBlocked, TaskRun
from .inventory import totals
from .routes import LEVEL, route
from .routes import DIRECTIONS
from minecraft_knowledge.vanilla import DEFAULT
from .approach import Approach, approach_path
from .production import Step, production
from .stone_search import StoneSearch
from .wood_search import WoodSearch
from .explore import Explore, refused
from .gather import Gather
from .recall import Sighting


MOVES = {"navigate", "up", "down", "excavate"}
REQUEST_LIMIT = 300  # The adapter refuses more on one connection.


def beside(here, station):
    """True for a station on the same level in an adjacent cell."""
    return bool(here and station) and here[1] == station[1] and abs(here[0]-station[0]) + abs(here[2]-station[2]) == 1


def lost(expected, stock):
    """True when something is missing. A late pickup is never a problem."""
    return any(stock.get(name, 0) < amount for name, amount in expected.items())


def drop_path(sample, drops, wanted):
    """Plan the shortest level route to a cell within pickup reach of a useful item."""
    if not sample:
        return None
    x, y, z = sample["center"]
    options = []
    for drop in drops:
        a, b, c = drop["position"]
        if drop["name"] not in wanted or not -.4 <= b-y <= 2:
            continue
        for p in ((floor(a)+i, floor(c)+j) for i in (-1, 0, 1) for j in (-1, 0, 1)):
            if max(abs(p[0]+.5-a), abs(p[1]+.5-c)) <= 1.1 and p != (x, z):
                with suppress(ValueError):
                    options.append(route(sample, p))
    options = [path for path in options if 1 < len(path) <= 11]
    return min(options, key=lambda path: (len(path), path)) if options else None


def station_site(sample, tried):
    """Plan to the nearest cell with an open neighbor for the station and two other ways out."""
    x, y, z = sample["center"]
    cells = {(x+i-5, z+j-5): cell for j, row in enumerate(sample["rows"]) for i, cell in enumerate(row)}

    def beside(p):
        return [(p[0]+dx, p[1]+dz) for dx, dz in DIRECTIONS.values()]

    def level(p):
        return cells.get(p, "?") in LEVEL

    options = []
    for p in cells:
        if (p[0], y, p[1]) in tried or not level(p) or sum(map(level, beside(p))) < 3:
            continue
        if any(cells.get(q) == "." for q in beside(p)):
            with suppress(ValueError):
                options.append(route(sample, p))
    options = [path for path in options if 1 < len(path) <= 11]
    return min(options, key=lambda path: (len(path), path)) if options else None


def refuse_mixed_planks(stock, product, knowledge=None):
    """Some orders wait for a matching stack instead of cutting more wood."""
    knowledge = knowledge or DEFAULT
    if product not in knowledge.policy["refuse_mixed_planks"]:
        return
    needed = next(i["count"] for i in knowledge.recipes[product]["inputs"] if i["item"] == "$planks")
    held = sum(stock.get(name, 0) for name in knowledge.planks)
    single = max(stock.get(rule["product"], 0) + rule["made"] * stock.get(raw, 0)
                 for raw, rule in knowledge.wood.items())
    if held >= needed and single < needed:
        raise TaskBlocked("Mixed planks require a matching stack in this adapter")


class CraftOrder:
    """Execute one order. Knowledge decides what to do next, this class only knows how."""
    def __init__(self, command, memory, quantity=1, product="crafting_table", facilities=list, search=None,
                 excavation_depth=0, knowledge=None):
        self.knowledge = knowledge or DEFAULT
        policy = self.knowledge.policy
        self.search = search or WoodSearch(self.knowledge)
        self.excavation_depth = excavation_depth
        if type(quantity) is not int or not 1 <= quantity <= policy["objective_max"]:
            raise ValueError(f"Craft target must be 1 to {policy['objective_max']}")
        # A raw material counts as extra units, "$log" as any kind of log.
        self.raw = product == "$log" or product in self.knowledge.gather
        if product not in self.knowledge.recipes and not self.raw and product not in self.knowledge.planks:
            raise ValueError("Unsupported craft")
        self.members = self.knowledge.tree_logs if product == "$log" else {product}
        self.base = None if self.raw else 0  # Units held before the order.
        self.product, self.facilities = product, facilities
        self.recipe = self.knowledge.recipes.get(product, {})
        self.uses_station = "station" in self.recipe
        self.mined = [i for i in self.knowledge.gathered_by("mine") if i in self.knowledge.raw_materials(product)]
        self.strategy = Strategy(policy["methods"], policy["responses"], budgets={"find_wood": 0})
        self.skills = dict(cut_exposed=self.cut_exposed, search_exposed=self.search_exposed,
                           excavate=self.start_excavation, recover=self.start_recovery, find_wood=self.find_wood,
                           pack_station=self.pack_station, find_site=self.find_site, fetch_drop=self.fetch_drop,
                           reclaim_station=self.reclaim_station)
        self.item = self.method = self.station = self.placed = None
        self.planned, self.confined, self.packing, self.can_pack = {}, False, None, True
        self.site, self.ground, self.worked = None, None, set()  # One staircase per position.
        self.fetching = self.collecting = False
        self.crowded = set()  # Positions without room for a station.
        self.bench = None  # The table he used last.
        self.refusals = 0  # Times something was in the way when he was about to place a station.
        self.quantity = quantity
        self.command, self.memory = command, memory
        self.phase = "inspect"
        self.stock = self.expected = self.health = self.target = None
        self.done = False
        self.actions = frozenset({"inspect", "craft", "place", "reclaim", "resources", "navigate", "up",
                                  "down", "harvest", "confirm-harvest"})
        if excavation_depth:
            self.actions |= {"excavate"}
        budget = policy["task_base"] + policy["task_per_item"] * quantity + policy["task_per_gather"] * self.workload()
        self.run = TaskRun(Task(f"Gather {quantity} more {product}" if self.raw else f"Have at least {quantity} {product} in inventory",
                                self.actions, min(budget, REQUEST_LIMIT)))

    def workload(self):
        """Pickups needed when starting with nothing, tools included."""
        try:
            steps = self.production({}, self.product, self.quantity)
        except ValueError:
            return 0  # Some ingredient cannot be gathered, but it may already be held.
        return sum(step.action == "gather" for step in steps)

    def production(self, stock, product, quantity, *args, **options):
        if product == "$log":
            # The search takes the best tree. Its species does not matter here.
            return [Step("gather", min(self.members), (), 1)] * quantity
        return production(stock, product, quantity, *args, knowledge=self.knowledge, **options)

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.done, capabilities=self.actions)

    async def checked(self, action, plan):
        if action == "resources":
            plan = dict(plan or {}, sweep=True)
        passed, events = await self.command(action, plan)
        if not passed:
            reason = events[-1]["result"].get("failure") if events else None
            if action == "place" and reason in ("placement-blocked-preconditions", "placement-blocked-aim"):
                raise TaskBlocked(f"No room for it any more ({reason})", "place.refused")
            if reason in ("daylight-required", "recipe-unavailable", "craft-blocked",
                          "placement-blocked", "station-changed"):
                raise TaskBlocked(reason)
            if action in ("harvest", "reclaim") and reason in ("pickup-unconfirmed", "harvest-precondition"):
                raise TaskBlocked(f"Pickup unconfirmed ({reason})", "missed")
            if action == "harvest" and self.phase == "gather" and reason in ("no-sight", "unsafe-target", "unsafe-neighbor"):
                raise TaskBlocked(f"Log refused before cutting ({reason})", "trunk_unsuitable")
            if refused(events):
                raise TaskBlocked("Route obstructed before departure. No movement", "obstructed")
            raise RuntimeError(f"{action} unconfirmed ({reason}). Inspect before retrying")
        ready = events[1]
        state = ready["state"]
        if (ready["dimension"] != "overworld" or state["health"] <= 0 or
                (self.health is not None and state["health"] < self.health)):
            raise RuntimeError("Health or dimension changed")
        stock = totals(state["inventory"])
        if action == "resources" and stock != self.stock:
            if not lost(self.stock, stock):
                raise TaskBlocked("Picked up extra items", "missed")
            raise TaskBlocked("Inventory changed while scouting. Recheck before harvesting")
        self.health = state["health"]
        final = events[-1]["result"].get("state") or state
        self.site = tuple(floor(v) for v in final.get("position", ()))
        if action in MOVES and self.phase != "navigate":
            self.station = None  # Only an approach promises that the station stays in reach.
        return passed, events

    def detect(self, scan):
        center = tuple(scan["survey"]["center"])
        options = self.search.candidates(scan, self.stock)
        if self.raw and self.members <= self.knowledge.tree_logs:
            options = [option for option in options if option[2]["name"] in self.members]
        if not options:
            return []
        _, position, log, self.branch_path = options[0]
        self.target = Sighting(log["name"], position, center, "live")
        return [log]

    # Decisions. JSON orders the alternatives, observed facts decide which apply.
    def facts(self):
        station = self.recipe.get("station")
        known = dict(excavation=self.excavation_depth, confined=self.confined, fresh_site=self.site not in self.worked,
                     own_station=beside(self.site, self.placed),
                     station_missing=self.can_pack and station and not self.stock.get(station, 0))
        return {name for name, true in known.items() if true}

    def respond(self, situation, detail, failure=None):
        """Start the preferred method for a situation, or stop with the original reason."""
        try:
            method = self.strategy.choose(situation, self.facts())
        except NoMethod as none:
            if failure is not None:
                raise failure
            note = f" ({none})" if none.exhausted else ""
            raise TaskBlocked(detail + note, situation) from none
        self.method = method
        self.skills[method.use]()
        return f"{detail}. Next: {method.id}"

    def unusable_tools(self, reported):
        """Held tools the adapter would refuse. Without a report, assume held tools work."""
        if reported is None:
            return ()
        working = {t["name"] for t in reported if t["remaining"] > 1}
        return {name for names in self.knowledge.tools.values() for name in names} - working

    def outstanding(self, item):
        """Units still missing, counting pickups made since the last plan."""
        return max(0, self.planned.get(item, 0) - self.stock.get(item, 0))

    # Skills. Each prepares the next bounded phase and nothing more.
    def cut_exposed(self):
        self.phase = "mine"
        self.child = Gather(self.checked, self.item, 1, knowledge=self.knowledge)

    def pack_station(self):
        """A placed station stays behind, so prepare a portable one before travelling."""
        self.packing = self.knowledge.recipes[self.product]["station"]
        self.expected = self.stock
        self.phase = "inspect"

    def reclaim_station(self):
        """Pick up the station this order placed and carry it along."""
        name = self.knowledge.recipes[self.product]["station"]
        self.expected = dict(self.stock, **{name: self.stock.get(name, 0) + 1})
        self.plan = dict(position=self.placed, before=self.stock, after=self.expected, minimumHealth=self.health)
        self.station = self.placed = None
        self.phase = "reclaim"

    def fetch_drop(self):
        """Read the real inventory, then walk to a dropped item if one is near."""
        self.expected, self.station, self.fetching = None, None, True
        self.phase = "inspect"

    def find_site(self):
        """Step to the nearest level spot with room for a station beside it."""
        self.crowded.add(self.site)
        path = station_site(self.ground, self.crowded) if self.ground else None
        if not path:
            raise TaskBlocked("No open level site for a table nearby", "place.no_site")
        self.phase = "navigate"
        self.plan = dict(path=path, y=self.ground["center"][1], daylightOnly=True, minimumHealth=self.health)

    def search_exposed(self):
        rule = self.method.settings
        legs = rule["excavation_legs"] if self.excavation_depth and "excavation_legs" in rule else rule["legs"]
        self.child = StoneSearch(self.checked, limit=legs, memory=self.memory, minimum_legs=rule.get("minimum_legs", 0),
                                 item=self.item, extended=bool(self.excavation_depth), knowledge=self.knowledge)
        self.phase = "stone-search"

    def start_excavation(self):
        self.worked.add(self.site)
        self.phase = "excavate"

    def start_recovery(self):
        self.phase = "recover"

    def find_wood(self):
        self.target = None
        self.phase = "search"
        self.child = Explore(self.checked, self.memory, detect=self.detect, search=self.search,
                             limit=self.method.settings["legs"], knowledge=self.knowledge)

    def gather(self):
        self.phase = "gather"
        self.child = Gather(self.checked, self.target.name, 1, self.target.position, knowledge=self.knowledge)

    async def inspect(self):
        _, events = await self.checked("inspect", dict(facilities=self.facilities()) if self.uses_station or self.mined else None)
        result = events[-1]["result"]
        self.stock = totals(events[1]["state"]["inventory"])
        if self.expected is not None and lost(self.expected, self.stock):
            raise RuntimeError("Inventory changed on reconnect. No further crafting")
        held = sum(self.stock.get(name, 0) for name in self.members)
        self.base = held if self.base is None else self.base
        held -= self.base
        if held >= self.quantity:
            self.done = True
            return f"Verified {held}/{self.quantity} {self.product} in inventory"
        self.confined = bool(self.excavation_depth and result.get("recoveryAvailable"))
        if self.confined and not self.mined:
            return self.respond("start.confined", "Verified staircase exit available")
        table = result.get("table")
        if self.station and (not table or table["position"] != self.station or not table["reachable"]):
            raise TaskBlocked("Expected table unavailable. No replacement placed")
        if self.uses_station and result.get("daylight") is not True:
            raise TaskBlocked("Daylight required for tool production")
        refuse_mixed_planks(self.stock, self.product, self.knowledge)
        if self.fetching:
            self.fetching = False
            path = drop_path(result.get("survey"), result.get("drops", ()),
                             {*self.knowledge.gather, self.recipe.get("station")})
            if path:
                self.phase, self.collecting = "navigate", True
                self.plan = dict(path=path, y=result["survey"]["center"][1], daylightOnly=True, minimumHealth=self.health)
                return f"Fetch a dropped item from {path[-1]}"
        worn = self.unusable_tools(result.get("tools"))
        if self.packing and self.stock.get(self.packing, 0):
            self.packing = None
        goal = (self.packing, 1) if self.packing else (self.product, self.quantity)
        if self.raw and not self.packing:
            missing = self.quantity - held
            steps = self.production({**self.stock, self.product: 0}, self.product, missing, bool(table), worn=worn)
        else:
            steps = self.production(self.stock, *goal, bool(table), worn=worn)
        self.planned = {i: self.stock.get(i, 0) + sum(s.action == "gather" and s.product == i for s in steps)
                        for i in self.mined}
        logs = sum(s.action == "gather" and s.product in self.knowledge.tree_logs for s in steps)
        self.strategy.budgets["find_wood"] = max(
            self.strategy.budgets["find_wood"],
            self.strategy.used["find_wood"] + logs + self.knowledge.policy["wood_extra_searches"] * bool(logs))
        for step in steps:
            # The campaign searches for ore and smelts. This order only knows the table and what is close by.
            if self.knowledge.recipes.get(step.product, {}).get("smelt") or step.action == "gather" and self.knowledge.ore(step.product):
                raise TaskBlocked(f"{step.product} needs a search or a furnace. Ask for it in chat")
        step = steps[0]
        if self.confined and step.action == "gather" and step.product in self.knowledge.tree_logs:
            return self.respond("start.confined", "Wood needed above ground")
        if step.action == "gather":
            self.item = step.product
            rule = self.knowledge.gather[self.item]["rule"]
            wanted = "a log" if rule == "adjacent_trunk" else self.item
            return self.respond("need." + rule, f"Need {wanted}")
        return self.prepare(step, table, result)

    def prepare(self, step, table, result):
        """Turn one planned craft or placement into an exact, verifiable action."""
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
        if step.action == "place" and not result.get("spot"):
            self.expected, self.ground = self.stock, result.get("survey")
            return self.respond("place.no_site", "No open level site for a table")
        self.expected = step.apply(self.stock)
        self.plan = dict(before=self.stock, after=self.expected, minimumHealth=self.health)
        self.phase = step.action
        if step.action == "place":
            self.station = self.placed = self.plan["position"] = result["spot"]
            return f"Place one {step.product} at {self.station}"
        raw, used = step.inputs[0]
        self.plan.update(ingredient=raw, used=used, product=step.product, made=step.made)
        if step.station:
            self.plan["station"] = self.bench = table["position"]
        return f"Plan {step.inputs} into {step.made} {step.product}"

    async def dig(self, *, recover):
        """Run one bounded excavation or ascent and reconcile whatever it collected."""
        items = [self.item] if self.item in self.mined else self.mined
        quantity = sum(self.outstanding(i) for i in items)
        plan = dict(recover=True) if recover else {}
        if items:
            plan["item"] = items[0]
        plan.update(maxDepth=self.excavation_depth, quantity=quantity if recover else max(1, quantity),
                    expectedStock=self.stock, minimumHealth=self.health)
        _, events = await self.checked("excavate", plan)
        result = events[-1]["result"]
        self.expected = totals(result["state"]["inventory"])
        return result["excavation"]

    async def step(self):
        try:
            return await self.act()
        except TaskBlocked as exc:
            if exc.reason == "missed":
                return self.respond("harvest.missed", str(exc), exc)
            if self.collecting and exc.reason == "obstructed":
                self.collecting, self.phase = False, "inspect"
                return "Dropped item is out of reach. Continuing without it"
            seeking = self.phase in ("search", "approach", "branch", "gather") or exc.reason == "need.adjacent_trunk"
            if not (self.packing and seeking):
                raise
            # A spare station is a convenience. Its absence must not end the order.
            self.packing, self.can_pack = None, False
            self.expected, self.phase = self.stock, "inspect"
            return f"{exc}. Continuing without a spare station"

    async def act(self):
        if self.phase == "inspect":
            return await self.inspect()
        if self.phase in ("place", "reclaim", "navigate", "craft"):
            action = self.phase
            try:
                await self.checked(action, self.plan)
            except TaskBlocked as exc:
                if exc.reason != "place.refused" or self.refusals >= 2:
                    raise
                # An animal may have walked there. Nothing was placed, so he looks again.
                self.refusals += 1
                self.station = self.placed = None
                self.expected, self.phase = self.stock, "inspect"
                return f"{exc}. Looking again"
            self.collecting = False
            self.phase = "inspect"
            return f"{action.capitalize()} completed. Reconnecting to verify table and inventory"
        if self.phase == "branch":
            await self.checked("navigate", self.plan)
            self.gather()
            return "Reached pickup column. Rechecking overhead log"
        if self.phase == "recover":
            report = await self.dig(recover=True)
            if not report.get("recovered"):
                raise TaskBlocked(f"Recovery blocked: {report['reason']}; inventory reconciled: {self.expected}")
            self.phase = "inspect"
            return "Recovered to open terrain; rechecking inventory"
        if self.phase == "excavate":
            report = await self.dig(recover=False)
            if report.get("recovered") is False:
                self.stock, self.confined = self.expected, True
                return self.respond("excavate.stranded",
                                    f"Excavation interrupted: {report['reason']}; inventory reconciled: {self.stock}")
            if not report["collected"]:
                self.stock = self.expected
                return self.respond("excavate.no_yield", f"Excavation found nothing: {report['reason']}")
            self.phase = "inspect"
            return f"Excavation returned with {report['collected']} {self.item}"
        if self.phase == "stone-search":
            detail = await self.child.step()
            if self.child.finished:
                if not self.child.found:
                    return self.respond("search.not_found", "No reachable exposed stone in search budget")
                self.phase = "inspect"
            return detail
        try:
            detail = await self.child.step()
        except TaskBlocked as exc:
            if self.phase == "mine" and exc.reason == "no_target":
                return self.respond("cut.no_target", str(exc), exc)
            if (self.phase, exc.reason) in (("gather", "trunk_unsuitable"), ("approach", "obstructed")):
                self.search.rejected.add(self.target.position)
                return self.respond("wood.unsuitable", str(exc), exc)
            raise
        return self.advance(detail)

    def advance(self, detail):
        """Move from a finished child task to the next phase."""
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
            self.child = Approach(self.checked, lambda: self.target, self.knowledge)
        elif self.phase == "approach" and self.child.done:
            self.gather()
        elif self.phase == "mine" and self.child.collected:
            self.collect(self.item)
        elif self.phase == "gather":
            if self.child.phase == "harvest":
                self.child.target["expectedStock"] = self.stock
                x, y, z = self.target.position
                offset = 0 if self.branch_path or self.child.target.get("remnant") else 2 if self.child.target.get("upper") else 1
                if self.child.target["target"] != [x, y + offset, z]:
                    raise TaskBlocked("Wood target changed before harvest")
            if self.child.collected:
                self.collect(self.target.name)
        return detail

    def collect(self, item):
        self.search.legs = 0  # Each further log gets the full travel budget.
        self.expected = dict(self.stock, **{item: self.stock.get(item, 0) + 1})
        self.phase = "inspect"


CraftTable = CraftOrder  # Existing table-order callers.
