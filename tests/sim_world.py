"""A small deterministic world behind the adapter command contract. No Minecraft, no Node."""
import json
from collections import Counter

Y = 64
SIDES = ((1, 0), (-1, 0), (0, 1), (0, -1))


class SimWorld:
    """Flat ground with trees, exposed stone and scripted excavation results."""
    def __init__(self, stock=(), trees=(), blocked=(), stone=(), sand=(), table=None, spot=True,
                 daylight=True, uses=59, digs=(), exits=(), leaves=(), plants=(), refuse=()):
        self.x = self.z = 0
        self.stock = Counter(dict(stock))
        self.trees = {tuple(p): 0 for p in trees}
        self.blocked = {tuple(p) for p in blocked}
        self.stone = {tuple(p) for p in stone}
        self.sand = {tuple(p) for p in sand}
        self.leaves = list(leaves)
        self.plants, self.refuse = {tuple(p) for p in plants}, {tuple(p) for p in refuse}
        self.table, self.spot, self.daylight = table, spot, daylight
        self.uses = {name: uses for name in self.stock if name.endswith("_pickaxe")}
        self.digs, self.exits = list(digs), list(exits)
        self.seen, self.trace = {}, []
        self.pending = None

    def state(self):
        return dict(health=20, position=[self.x+.5, Y, self.z+.5],
                    inventory=[dict(name=k, count=v) for k, v in sorted(self.stock.items()) if v])

    def near(self, points, r=5):
        return sorted(p for p in points if max(abs(p[0]-self.x), abs(p[1]-self.z)) <= r)

    def cell(self, p):
        if p in self.trees or p in self.blocked or (self.table and p == (self.table[0], self.table[2])):
            return "#"
        return "+" if p in self.stone or p in self.sand else "p" if p in self.plants else "."

    def survey(self):
        return dict(center=[self.x, Y, self.z], rows=["".join(
            self.cell((self.x+i, self.z+j)) for i in range(-5, 6)) for j in range(-5, 6)])

    def tools(self):
        return [dict(name=n, remaining=self.uses.setdefault(n, 59), slot=10+i)
                for i, n in enumerate(("wooden_pickaxe", "stone_pickaxe")) if self.stock[n]]

    def scan(self):
        sample = self.survey()
        for j, row in enumerate(sample["rows"]):
            for i, value in enumerate(row):
                self.seen[self.x+i-5, self.z+j-5] = value
        logs, hits = [], list(self.leaves)
        for p in self.near(self.trees, 24):
            cut = self.trees[p]
            hits += [dict(name="oak_log", position=[p[0], y, p[1]]) for y in range(Y, Y+4)
                     if cut < 1 or y != Y+1 if cut < 2 or y != Y+2]
            if p in self.near(self.trees):
                logs.append(dict(name="oak_log", position=[p[0], Y, p[1]],
                                 **({"gap": True} if cut == 1 else {"depleted": True} if cut > 1 else {})))
        for p in self.near(self.blocked, 24):
            hits.append(dict(name="oak_log", position=[p[0], Y, p[1]]))
            if p in self.near(self.blocked):
                logs.append(dict(name="oak_log", position=[p[0], Y, p[1]]))
        tools = self.tools()
        cuts = [dict(position=[a, Y, c], ground=False, stands=[
                    [a+i, c+j] for i, j in SIDES if max(abs(a+i-self.x), abs(c+j-self.z)) <= 5
                    and self.cell((a+i, c+j)) == "."]) for a, c in self.near(self.stone)]
        return dict(survey=sample, logs=logs, clues=[], overhead=[], columns=[], ground=[],
                    targets=[dict(name="sand", position=[a, Y, c]) for a, c in self.near(self.sand)],
                    vision=dict(hits=hits, sweep=True), daylight=self.daylight, confirmedLog=True,
                    mining=dict(tools=tools, cuts=[c for c in cuts if c["stands"]] if tools else []))

    def memory(self):
        return (self.x, Y, self.z), dict(self.seen)

    def gain(self, item, name=None):
        self.stock[item] += 1
        if name:
            self.uses[name] -= 1

    async def command(self, action, plan):
        self.trace.append([action, json.loads(json.dumps(plan, default=list))])
        ready, result = dict(dimension="overworld", state=self.state()), {}
        if action == "inspect":
            table = None
            if self.table and max(abs(self.table[0]-self.x), abs(self.table[2]-self.z)) <= 5:
                near = abs(self.table[0]-self.x)+abs(self.table[2]-self.z) <= 3
                table = dict(position=list(self.table), reachable=near)
            result = dict(inspected=True, daylight=self.daylight, table=table, survey=self.survey(),
                          tools=self.tools(), spot=[self.x-1, Y, self.z] if self.spot and not table else None)
            if self.exits and self.exits[0]:
                result["recoveryAvailable"] = True
        elif action == "resources":
            result = self.scan()
        elif action == "navigate":
            assert all(self.cell(tuple(p)) in ".p" for p in plan["path"]), plan
            if self.refuse & {tuple(p) for p in plan["path"]}:
                return False, [dict(event="login"), ready, dict(event="end", result=dict(
                    failure="terrain-obstruction", completed=0, state=self.state(), survey=self.survey()))]
            self.x, self.z = plan["path"][-1]
        elif action == "harvest":
            a, _, c = plan["target"]
            assert abs(a-self.x)+abs(c-self.z) == 1
            if (a, c) in self.trees:
                self.trees[a, c] += 1
                self.gain("oak_log")
            elif (a, c) in self.sand:
                self.sand.remove((a, c))
                self.gain("sand")
            else:
                self.stone.remove((a, c))
                self.gain("cobblestone", plan["tool"]["name"])
        elif action == "confirm-harvest":
            result = dict(removed=True, tools=self.tools())
        elif action in ("craft", "place", "reclaim"):
            assert +self.stock == Counter(plan["before"]), (self.stock, plan)
            self.stock = Counter(plan["after"])
            if plan.get("product", "").endswith("_pickaxe"):
                self.uses[plan["product"]] = 59  # A fresh tool joins any worn one.
            if action == "place":
                self.table, self.exits = tuple(plan["position"]), []
            elif action == "reclaim":
                assert self.table == tuple(plan["position"])
                self.table = None
        elif action == "excavate":
            if plan.get("recover"):
                good = self.exits.pop(0) if self.exits else True
                result["excavation"] = dict(recovered=good, reason="recovered" if good else "no-verified-ascent",
                                            collected=0, depth=0)
            else:
                dug = self.digs.pop(0) if self.digs else 0
                lost = dug < 0
                dug = min(abs(dug), plan["quantity"])
                self.stock["cobblestone"] += dug
                result["excavation"] = dict(recovered=not lost, collected=dug, depth=2,
                                            reason="route-changed" if lost else "collected" if dug else "depth-limit")
        else:
            raise AssertionError(action)
        result["state"] = self.state()
        return True, [dict(event="login"), ready, dict(event="end", result=result)]
