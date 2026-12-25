"""Bounded gathering orders. Each confirmed pickup requires a fresh target."""
from ai_agent_core.task_core import Task, TaskBlocked, TaskRun
from minecraft_interface.inventory import totals
from minecraft_interface.plan import route
from minecraft_interface.resources import approaches, count
from minecraft_knowledge.vanilla import DEFAULT


def parse_order(words, knowledge=None):
    knowledge = knowledge or DEFAULT
    if len(words) != 3 or words[0] != "gather" or words[1] not in knowledge.blocks_gathered:
        raise ValueError("Use gather <resource> <quantity>. Available: " + ", ".join(knowledge.blocks_gathered))
    item, number = words[1:]
    limit = knowledge.limit(item)
    if number not in {str(n) for n in range(1, limit + 1)}:
        raise ValueError(f"Use a quantity of 1 to {limit} for {item}")
    return item, int(number)


def trunk_target(scan, item, expected=None):
    """Select one visible cut on an adjacent intact or previously cut trunk."""
    x, y, z = scan["survey"]["center"]
    wood = {tuple(h["position"]) for h in scan["vision"]["hits"] if h["name"] == item}
    options = []
    for log in scan["logs"]:
        a, b, c = log["position"]
        if log["name"] == item and (expected is None or (a,b,c) == expected) and b == y and abs(a-x) + abs(c-z) == 1:
            if log.get("gap") is True:
                if (a, y+2, c) in wood:
                    options.append([a, y+2, c])
            elif (a, y+1, c) in wood and not log.get("depleted"):
                # Low leaves may hide the log above. The adapter still confirms it before cutting.
                options.append([a, y+1, c])
    if len(options) != 1:
        raise TaskBlocked("Need exactly one adjacent matching trunk with a visible harvestable log",
                          "trunk_unsuitable")
    return options[0]


def mining_plan(scan, collected, item=None, knowledge=None):
    """Choose a tool by preference and the easiest safe cut that yields the item."""
    knowledge = knowledge or DEFAULT
    item = item or knowledge.gathered_by("mine")[0]
    rule = knowledge.gather[item]
    kind, source = rule["tool"], rule["source"]
    order = knowledge.policy["tool_preference"][kind]
    mining = scan.get("mining", {})
    usable = [t for t in mining.get("tools", []) if t["remaining"] > 1 and t.get("name", order[0]) in order]
    tool = min(usable, key=lambda t: order.index(t.get("name", order[0])), default=None)
    if not tool:
        names = " or ".join(name.removesuffix("_pickaxe") for name in knowledge.tools[kind])
        raise TaskBlocked(f"Need an unenchanted {names} pickaxe with at least two uses left", "tool_missing")
    sample = scan["survey"]
    x,y,z = sample["center"]
    options = []
    for cut in mining.get("cuts", []):
        a,b,c = cut["position"]
        if cut.get("block", source) != source:
            continue
        if (a,b,c) in collected or (b != y-int(cut["ground"]) and not (cut.get("side") and b == y+1)) or (a,c)==(x,z):
            continue
        for stand in cut["stands"]:
            if abs(a-stand[0])+abs(c-stand[1]) != 1:
                continue
            try:
                path = route(sample, tuple(stand))
            except ValueError:
                continue
            if len(path) <= 11 and (a,c) not in path:
                options.append((cut["ground"], len(path), not cut.get("side", False), cut["position"], path))
    if not options:
        raise TaskBlocked(f"Confirmed {len(collected)} so far. No safe exposed {source} within the local survey",
                          "no_target")
    ground, _, _, target, path = min(options)
    return tool, ground, target, path


class Gather:
    def __init__(self, command, item, quantity, expected=None, knowledge=None):
        self.knowledge = knowledge or DEFAULT
        self.expected = expected
        self.command = command
        self.item, self.quantity = parse_order(["gather", item, str(quantity)], self.knowledge)
        self.rule = self.knowledge.gather[item]["rule"]
        self.phase = "resources"
        self.plan = None
        self.collected = set()
        self.initial = None
        self.health = None
        self.run = TaskRun(Task(f"Gather {quantity} additional {item}",
                                frozenset({"resources", "navigate", "harvest", "confirm-harvest"}),
                                4 * quantity))

    async def execute(self):
        return await self.run.execute(self.step, lambda: len(self.collected) == self.quantity,
                                      capabilities={"resources", "navigate", "harvest", "confirm-harvest"})

    def select(self, scan, state):
        if scan.get("daylight") is not True:
            raise TaskBlocked("Daylight required before gathering")
        before = count(state, self.item)
        if self.initial is None:
            self.initial = before
        if before != self.initial + len(self.collected):
            raise TaskBlocked("Inventory changed between pickups")
        ground = False
        path = None
        if self.rule == "mine":
            tool, ground, target, path = mining_plan(scan, self.collected, self.item, self.knowledge)
            self.tools = scan["mining"]["tools"]
            approach = list(path[-1])
            if len(path) == 1:
                path = None
        elif self.rule == "adjacent_trunk":
            x, y, z = scan["survey"]["center"]
            remnant = self.expected and any(h.get("remnant") and h["name"]==self.item
                and tuple(h["position"])==self.expected for h in scan["logs"])
            if remnant:
                target = list(self.expected)
                if target[1]!=y or abs(target[0]-x)+abs(target[2]-z)!=1:
                    raise TaskBlocked("Stump no longer adjacent")
            elif self.expected and self.expected[1] > y:
                target = list(self.expected)
                if (target[0::2] != [x,z] or not any(
                        h["name"] == self.item and h["position"] == target
                        for h in scan.get("overhead", []))):
                    raise TaskBlocked("Overhead pickup column unavailable", "trunk_unsuitable")
            else:
                target = trunk_target(scan, self.item, self.expected)
            approach = [x, z]
        elif self.rule == "raised":
            choice = next((c for c in approaches(scan) if c["name"] == self.item
                           and tuple(c["position"]) not in self.collected), None)
            if not choice:
                x, y, z = scan["survey"]["center"]
                for candidate in scan.get("ground", []):
                    a, b, c = candidate["position"]
                    if (candidate["name"] == self.item and b == y-1 and
                            abs(a-x) + abs(c-z) == 1 and (a,b,c) not in self.collected):
                        choice = dict(position=[a,b,c], approach=[x,z], steps=0)
                        ground = True
                        break
            if not choice:
                raise TaskBlocked(f"Collected {len(self.collected)}/{self.quantity}. "
                                  f"No safe raised or adjacent ground {self.item}", "no_target")
            target, approach = choice["position"], choice["approach"]
            if choice["steps"]:
                path = route(scan["survey"], approach)
        else:
            raise TaskBlocked("Unsupported selection rule")
        self.target = dict(target=target, item=self.item, approach=approach,
                           minimumHealth=self.health, before=before, daylightOnly=True)
        if self.rule == "adjacent_trunk" and remnant:
            self.target["remnant"] = True
        elif self.rule == "adjacent_trunk" and target[1] >= scan["survey"]["center"][1]+3:
            self.target["overhead"] = True
        elif self.rule == "adjacent_trunk" and target[1] == scan["survey"]["center"][1]+2:
            self.target["upper"] = True
        if self.rule == "mine":
            self.target.update(tool=tool, expectedStock=totals(state["inventory"]))
            if any(c.get("side") and c["position"] == target for c in scan["mining"]["cuts"]):
                self.target["side"] = True
        if ground:
            self.target["ground"] = True
        if path:
            self.phase = "navigate"
            self.plan = dict(path=path, y=scan["survey"]["center"][1], minimumHealth=self.health, daylightOnly=True)
        else:
            self.phase, self.plan = "harvest", self.target
        if self.rule == "mine":
            source = self.knowledge.gather[self.item]["source"]
            return f"Mine {source} at {target} from {approach} with {tool['name']} ({tool['remaining']} uses left)"
        return f"Selected {self.item} at {target} from {approach}"

    async def step(self):
        passed, events = await self.command(self.phase, self.plan)
        if not passed:
            reason = events[-1]["result"].get("failure") if events else None
            if reason == "daylight-required":
                raise TaskBlocked("Daylight required before gathering")
            raise RuntimeError(f"{self.phase}: {reason}. Inspect before any further dig")
        ready, result = events[1], events[-1]["result"]
        state = ready["state"]
        health = state["health"]
        if ready["dimension"] != "overworld" or health <= 0 or (
                self.health is not None and health < self.health):
            raise RuntimeError("Wrong dimension or health dropped")
        self.health = health
        if self.phase == "resources":
            return self.select(result, state)
        if self.phase == "navigate":
            if result["state"]["health"] < health:
                raise RuntimeError("Damage during approach")
            self.phase, self.plan = "harvest", self.target
            return "Reached approach"
        if self.phase == "harvest":
            self.phase = "confirm-harvest"
            return "One dig completed. Checking pickup after reconnecting"
        if count(state, self.item) < self.initial + len(self.collected) + 1:
            raise RuntimeError("Unexpected stock after reconnect")
        if self.rule == "mine":
            tool = self.target["tool"]
            expected = [(t["name"], t["remaining"]) for t in self.tools]
            expected.remove((tool["name"], tool["remaining"]))
            expected.append((tool["name"], tool["remaining"]-1))
            actual = [(t["name"], t["remaining"]) for t in result.get("tools", [])]
            stock = dict(self.target["expectedStock"], **{self.item: self.target["before"]+1})
            if (result.get("removed") is not True or sorted(actual) != sorted(expected)
                    or totals(state["inventory"]) != stock):
                raise RuntimeError("Pickaxe wear or stone removal unconfirmed")
        self.collected.add(tuple(self.target["target"]))
        self.phase, self.plan = "resources", None
        detail = f"Confirmed {len(self.collected)}/{self.quantity} additional {self.item}"
        if self.rule == "mine":
            detail += f". Pickaxe uses remaining {tool['remaining']-1}"
        elif self.rule == "adjacent_trunk":
            from .supplies import table_readiness
            detail += ". " + table_readiness(totals(state["inventory"]), {}, self.knowledge)
        return detail
