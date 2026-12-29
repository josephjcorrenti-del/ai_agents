"""Rank verified cuts and possible sources separately. Memory never permits a dig."""
import json
from collections import Counter, defaultdict
from copy import deepcopy
from math import hypot

from ai_agent_core.choice import Estimate
from ai_agent_core.state import follow
from ai_agent_core.task_core import TaskBlocked
from .routes import LEVEL, route
from minecraft_knowledge.vanilla import DEFAULT, knowledge_for
from .approach import approach_path
from .landscape import Landscape, potential
from ai_agent_core.state import folder as private


def distance(a, b):
    return hypot(a[0]-b[0], a[-1]-b[-1])


class WoodSearch:
    def __init__(self, knowledge=None):
        self.knowledge = knowledge or DEFAULT
        self.rules = self.knowledge.policy["wood"]
        self.steps = self.knowledge.policy["leg_steps"]
        self.land = Landscape(self.knowledge)
        self.trail = []
        self.spent = set()
        self.misses = Counter()
        self.visited = set()
        self.rejected = set()
        self.trees = {}
        self.goal = None
        self.given_up = set()
        self.legs = 0
        self.origin = None

    def observe(self, scan):
        center = tuple(scan["survey"]["center"])
        self.land.observe(scan)
        if self.origin is None:
            self.origin = center
        self.visited.add(center)
        for log in scan["logs"]:
            p = tuple(log["position"])
            if log.get("depleted") or log.get("obstructed"):
                self.spent.add(p)
            else:
                self.spent.discard(p)
        self.remember_trees(scan, center)
        if not any(h["name"] in self.knowledge.tree_logs and not h.get("depleted") and not h.get("obstructed") for h in scan["logs"]):
            for point, _, _ in self.clusters(scan):
                if distance(point, center) <= 5:
                    self.misses[point] += 1

    def used(self, x, y, z):
        return any(abs(y-b) <= self.rules["spent_height"] and distance((x,z), (a,c)) <= self.rules["spent_radius"]
                   for a,b,c in self.spent | self.rejected)

    def remember_trees(self, scan, center):
        """Keep the lowest log seen in each trunk, so a tree out of view is not forgotten."""
        seen = {}
        for hit in scan["vision"]["hits"]:
            x, y, z = hit["position"]
            if hit["name"] in self.knowledge.tree_logs:
                seen[x,z] = min(y, seen.get((x,z), y))
        for column, y in self.trees.items():
            # Standing next to a trunk without seeing it means it is gone.
            if column not in seen and distance(column, center) > 2:
                seen[column] = y
            elif column in seen:
                seen[column] = min(y, seen[column])
        self.trees = seen

    def toward_tree(self, scan):
        """Commit to one seen trunk on another level and give it up only when nothing leads closer."""
        y = scan["survey"]["center"][1]
        while True:
            options = []
            for (a,c), base in self.trees.items():
                if (a,c) in self.given_up or self.used(a,base,c) or self.goal not in (None,(a,c)):
                    continue
                if base != y:
                    options += self.steps_toward(scan, (a,c), base)
                elif self.goal:
                    options += self.walks_toward(scan, (a,c))
            if options:
                _, _, _, self.goal, path = min(options)
                return path
            if self.goal is None:
                return None
            self.given_up.add(self.goal)
            self.goal = None

    def walks_toward(self, scan, tree):
        """Level legs that end closer to a trunk rooted at this height."""
        x,y,z = scan["survey"]["center"]
        for x_offset, z_offset in ((i,j) for i in range(-5,6) for j in range(-5,6)):
            end = x+x_offset, z+z_offset
            left = distance(end, tree)
            if left >= distance((x,z), tree) or (end[0],y,end[1]) in self.visited:
                continue
            try:
                path = route(scan["survey"], end)
            except ValueError:
                continue
            if len(path)-1 <= self.steps:
                yield left, len(path), end, tree, path

    def steps_toward(self, scan, tree, base):
        """Legs to a one-block step in the direction of the trunk's level. The live check decides."""
        sample = scan["survey"]
        x,y,z = sample["center"]
        if self.land.climbs >= self.rules["climb_limit"]:
            return
        rise = 1 if base > y else -1
        ledges = {tuple(p) for p in (scan.get("landscape") or {}).get("ledges", [])}
        cells = {(x+i-5, z+j-5): cell for j,row in enumerate(sample["rows"]) for i,cell in enumerate(row)}
        for landing, cell in cells.items():
            if cell != ("+" if rise > 0 else "-") or (landing[0],y+rise,landing[1]) in self.visited:
                continue
            for dx,dz in ((1,0),(-1,0),(0,1),(0,-1)):
                stance = landing[0]+dx, landing[1]+dz
                here = stance == (x,z)
                if here and (landing[0],y+rise,landing[1]) not in ledges:
                    continue
                # Climbing needs clear feet, so a stance among plants does not count.
                if not here and (cells.get(stance) != "." or (stance[0],y,stance[1]) in self.visited):
                    continue
                try:
                    path = [(x,z)] if here else route(sample, stance)
                except ValueError:
                    continue
                steps = len(path)-1
                total = steps + 1 + distance(landing, tree)
                if steps <= self.steps and total <= distance((x,z), tree) + self.rules["step_detour"]:
                    yield total + abs(base-y), steps, landing, tree, [(x,z),landing] if here else path

    def clusters(self, scan):
        # One vote per column. Separate nearby trees from a distant tree line.
        groups = defaultdict(set)
        for hit in scan["vision"]["hits"]:
            x, y, z = hit["position"]
            p = (x, z)
            if self.used(x,y,z):
                continue
            if hit["name"] in self.knowledge.blocks["leaves"] | self.knowledge.blocks["log"]:
                groups[x//self.rules["cluster_size"],z//self.rules["cluster_size"]].add((x,z,hit["name"] in self.knowledge.tree_logs))
        for columns in groups.values():
            points = {(x,z) for x,z,_ in columns}
            p = tuple(round(sum(v)/len(points)) for v in zip(*points))
            wood = any(w for _,_,w in columns)
            misses = sum(n for q,n in self.misses.items() if distance(q,p) <= self.rules["miss_radius"])
            confidence = (self.rules["wood_confidence"] if wood else self.rules["foliage_confidence"] if len(points) >= self.rules["foliage_min_columns"] else self.rules["sparse_confidence"])/(1+misses)
            yield_estimate = min(self.rules["yield_cap"], 1 + len(points)/self.rules["yield_divisor"])
            yield p, confidence, yield_estimate

    def return_leg(self, scan, limit):
        """Use recent viewpoints as destinations. Replan each leg from live data."""
        sample = scan["survey"]
        here = tuple(sample["center"])
        x,y,z = here
        if not self.land.crowns or here not in self.trail:
            return None
        index = max(i for i,p in enumerate(self.trail) if p == here)
        for n in range(index-1, max(-1,index-1-self.rules["return_memory"]), -1):
            a,b,c = self.trail[n]
            if (a,b,c) in self.visited:
                return None
            if any(b == h and max(abs(a-u),abs(c-v)) <= 5
                   for u,h,v in self.land.crowns):
                break
        else:
            return None
        a,b,c = self.trail[index-1]
        if b != y:
            live = scan.get("landscape") or {}
            if (self.land.climbs < self.rules["climb_limit"] and abs(b-y)==1 and abs(a-x)+abs(c-z)==1
                    and [a,b,c] in live.get("ledges", [])
                    and sample["rows"][5+c-z][5+a-x] == ("+" if b>y else "-")):
                return [(x,z),(a,c)]
            return None
        try:
            path = route(sample,(a,c))
        except ValueError:
            return None
        return path if 1 < len(path) <= limit+1 else None

    def choose_route(self, scan, seen, *, elevation=False):
        from .explore import footprint
        sample = scan["survey"]
        x,y,z = sample["center"]
        if elevation:
            back = self.return_leg(scan, self.steps)
            if back:
                return back, "return toward remembered overhead log"
            path = self.toward_tree(scan)
            if path:
                return path, "a tree on another level"
        known = set(seen) | footprint(x,z)
        clusters = list(self.clusters(scan))
        start = self.origin or sample["center"]
        choices = []
        live = scan.get("landscape") or {}
        center = (x,y,z)
        hints = list(self.land.hints(center,live))
        if elevation and self.land.climbs < self.rules["climb_limit"]:
            for a,b,c in live.get("ledges",[]):
                if abs(a-x)+abs(c-z)!=1 or abs(b-y)!=1 or (a,b,c) in self.visited:
                    continue
                if sample["rows"][c-z+5][a-x+5] != ("+" if b>y else "-"):
                    continue
                boost,reason,penalty = self.land.adjustment(center,(a,c),hints)
                toward = max(((distance(center,p)-distance((a,c),p))*conf*n
                              for p,conf,n in clusters),default=0)
                vista = b>y and potential(live.get("biome"), self.land.rules)<0
                benefit = 1 + self.rules["climb_benefit"]*max(boost,toward,0) + self.rules["vista_benefit"]*vista
                if not boost and toward<=0 and not vista:
                    continue
                label = reason if boost>0 else "higher viewpoint" if vista else "possible wood cluster"
                score = Estimate(1,self.rules["climb_effort"],self.rules["climb_risk"],benefit).cost()*penalty
                choices.append((score,0,(a,c),[(x,z),(a,c)],label))
        for goal in sorted(footprint(x,z)):
            if (goal[0],y,goal[1]) in self.visited or not 0 < abs(x-goal[0])+abs(z-goal[1]) <= self.steps:
                continue
            try:
                path = route(sample, goal)
            except ValueError:
                continue
            steps = len(path)-1
            if steps > self.steps:
                continue
            gain = len(footprint(*goal)-known)
            best = max(((distance((x,z),p)-distance(goal,p))*c*n for p,c,n in clusters), default=0)
            boost,label,penalty = self.land.adjustment(center,goal,hints)
            if not gain and best <= 0 and not boost:
                # Permit crossing previously surveyed ground toward a new frontier.
                projected = (2*goal[0]-x, 2*goal[1]-z)
                gain = len(footprint(*projected)-known)/self.rules["frontier_divisor"]
                if not gain:
                    continue
            # Avoid looping back for a thin strip of new cells near the origin.
            progress = distance(goal,start) - distance((x,z),start)
            if not boost and best <= 0 and progress <= 0 and gain < self.rules["minimum_gain"]:
                continue
            benefit = gain/self.rules["coverage_divisor"] + self.rules["cluster_weight"]*max(0,best) + self.rules["progress_weight"]*max(0,progress)
            score = Estimate(steps, self.rules["travel_effort"], 0, benefit+boost).cost()*penalty
            reason = "possible wood cluster" if best > 0 else "unexplored terrain"
            choices.append((score, -gain, goal, path, label if boost>max(0,self.rules["cluster_weight"]*best) else reason))
        if choices:
            return min(choices)[-2:]
        if isinstance(seen, dict):
            # Traverse known level ground toward a viewpoint that adds map cells.
            # Only the first few steps within the current survey may be executed.
            from collections import deque
            queue = deque([[(x,z)]])
            reached = {(x,z)}
            while queue:
                path = queue.popleft()
                a,b = path[-1]
                if len(path)>self.steps+1 and len(footprint(a,b)-known)>=self.rules["minimum_gain"]:
                    for endpoint in reversed(path[1:self.steps+1]):
                        if (endpoint[0],y,endpoint[1]) in self.visited:
                            continue
                        try:
                            leg = route(sample,endpoint)
                        except ValueError:
                            continue
                        if len(leg)<=self.steps+1:
                            return leg, "mapped route to unexplored terrain"
                if len(path)>self.rules["frontier_steps"]:
                    continue
                for q in ((a+1,b),(a-1,b),(a,b+1),(a,b-1)):
                    if q not in reached and seen.get(q) in tuple(LEVEL):
                        reached.add(q)
                        queue.append(path+[q])
        return None, None

    def candidates(self, scan, stock):
        sample = scan["survey"]
        _, y, _ = sample["center"]
        choices = []
        for log in scan["logs"] + scan.get("overhead", []) + scan.get("columns", []):
            p = tuple(log["position"])
            name = log["name"]
            if name not in self.knowledge.tree_logs or log.get("depleted") or log.get("obstructed") or p in self.rejected:
                continue
            high = p[1] > y
            try:
                if high:
                    path = route(sample, (p[0],p[2]))
                    if len(path) > 11 or not 3 <= p[1]-y <= 5:
                        continue
                    changes = 0
                else:
                    path = approach_path(sample,p)
                    if path[-1][1] != p[1]:
                        continue
                    changes = sum(a[1]!=b[1] for a,b in zip(path,path[1:]))
            except (TaskBlocked, ValueError):
                continue
            matching = stock.get(name,0) or stock.get(self.knowledge.wood[name]["product"],0)
            estimate = Estimate(len(path)-1, self.rules["matching_effort"] if matching else self.rules["other_effort"], self.rules["elevation_risk"]*changes + self.rules["overhead_risk"]*high,
                                1 if high or log.get("gap") else 2, pickup=self.rules["overhead_pickup"] if high else self.rules["normal_pickup"])
            choices.append((estimate.cost(), p, log, path if high else None))
        return sorted(choices, key=lambda row: row[:2])


def history(config):
    path = private() / "sessions.jsonl"
    if not path.exists():
        return WoodSearch(knowledge_for(config))
    scope = {k: config[k] for k in ("host","port","world","version","username")}

    def add(search, lines):
        for line in lines:
            if '"resources"' not in line:
                continue
            try:
                row = json.loads(line)
                if not row["passed"] or "resources" not in row:
                    continue
                actual = row["observation"]["scope"]
                if actual["dimension"] != "overworld" or any(actual[k]!=v for k,v in scope.items()):
                    continue
                scan = row["resources"]
                if scan.get("vision", {}).get("sweep"):
                    search.observe(scan)
                    point = tuple(scan["survey"]["center"])
                    if not search.trail or search.trail[-1] != point:
                        search.trail = search.trail[-31:] + [point]
            except (TypeError, ValueError, KeyError, AttributeError, IndexError):
                continue

    known = follow(path, ("wood", *scope.values()), lambda: WoodSearch(knowledge_for(config)), add)
    # A copy, because the search goes on with it. What it was told about the game stays the same.
    search = deepcopy(known, {id(same): same for same in (known.knowledge, known.rules, known.land.rules, known.land.logs)})
    search.land.previous = None
    search.visited.clear()
    search.trees.clear()
    search.origin = None
    return search
