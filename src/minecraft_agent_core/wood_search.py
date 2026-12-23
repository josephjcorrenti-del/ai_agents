"""Rank verified cuts and possible sources separately. Memory never permits a dig."""
import json
from collections import Counter, defaultdict
from math import hypot
from pathlib import Path

from ai_agent_core.choice import Estimate
from ai_agent_core.task_core import TaskBlocked
from minecraft_interface.plan import route
from minecraft_knowledge.vanilla import TREE_LOGS, POLICY

WOOD = POLICY["wood"]
from .approach import approach_path
from .landscape import Landscape, potential


def distance(a, b):
    return hypot(a[0]-b[0], a[-1]-b[-1])


class WoodSearch:
    def __init__(self):
        self.land = Landscape()
        self.trail = []
        self.spent = set()
        self.misses = Counter()
        self.visited = set()
        self.rejected = set()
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
        if not any(h["name"] in TREE_LOGS and not h.get("depleted") and not h.get("obstructed") for h in scan["logs"]):
            for point, _, _ in self.clusters(scan):
                if distance(point, center) <= 5:
                    self.misses[point] += 1

    def clusters(self, scan):
        # One vote per column. Separate nearby trees from a distant tree line.
        groups = defaultdict(set)
        for hit in scan["vision"]["hits"]:
            x, y, z = hit["position"]
            p = (x, z)
            if any(abs(y-b) <= 10 and distance(p, (a,c)) <= 5 for a,b,c in self.spent | self.rejected):
                continue
            if hit["name"].endswith(("_leaves", "_log")):
                groups[x//WOOD["cluster_size"],z//WOOD["cluster_size"]].add((x,z,hit["name"] in TREE_LOGS))
        for columns in groups.values():
            points = {(x,z) for x,z,_ in columns}
            p = tuple(round(sum(v)/len(points)) for v in zip(*points))
            wood = any(w for _,_,w in columns)
            misses = sum(n for q,n in self.misses.items() if distance(q,p) <= 4)
            confidence = (WOOD["wood_confidence"] if wood else WOOD["foliage_confidence"] if len(points) >= WOOD["foliage_min_columns"] else WOOD["sparse_confidence"])/(1+misses)
            yield_estimate = min(WOOD["yield_cap"], 1 + len(points)/WOOD["yield_divisor"])
            yield p, confidence, yield_estimate

    def return_leg(self, scan, limit):
        """Use recent viewpoints as destinations. Replan each leg from live data."""
        sample = scan["survey"]
        here = tuple(sample["center"])
        x,y,z = here
        if not self.land.crowns or here not in self.trail:
            return None
        index = max(i for i,p in enumerate(self.trail) if p == here)
        for n in range(index-1, max(-1,index-13), -1):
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
            if (self.land.climbs < WOOD["climb_limit"] and abs(b-y)==1 and abs(a-x)+abs(c-z)==1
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
        from .explore import footprint, LEG_STEPS
        sample = scan["survey"]
        x,y,z = sample["center"]
        if elevation:
            back = self.return_leg(scan, LEG_STEPS)
            if back:
                return back, "return toward remembered overhead log"
        known = set(seen) | footprint(x,z)
        clusters = list(self.clusters(scan))
        start = self.origin or sample["center"]
        choices = []
        live = scan.get("landscape") or {}
        center = (x,y,z)
        hints = list(self.land.hints(center,live))
        if elevation and self.land.climbs < WOOD["climb_limit"]:
            for a,b,c in live.get("ledges",[]):
                if abs(a-x)+abs(c-z)!=1 or abs(b-y)!=1 or (a,b,c) in self.visited:
                    continue
                if sample["rows"][c-z+5][a-x+5] != ("+" if b>y else "-"):
                    continue
                boost,reason,penalty = self.land.adjustment(center,(a,c),hints)
                toward = max(((distance(center,p)-distance((a,c),p))*conf*n
                              for p,conf,n in clusters),default=0)
                vista = b>y and potential(live.get("biome"))<0
                benefit = 1 + WOOD["climb_benefit"]*max(boost,toward,0) + WOOD["vista_benefit"]*vista
                if not boost and toward<=0 and not vista:
                    continue
                label = reason if boost>0 else "higher viewpoint" if vista else "possible wood cluster"
                score = Estimate(1,WOOD["climb_effort"],WOOD["climb_risk"],benefit).cost()*penalty
                choices.append((score,0,(a,c),[(x,z),(a,c)],label))
        for goal in sorted(footprint(x,z)):
            if (goal[0],y,goal[1]) in self.visited or not 0 < abs(x-goal[0])+abs(z-goal[1]) <= LEG_STEPS:
                continue
            try:
                path = route(sample, goal)
            except ValueError:
                continue
            steps = len(path)-1
            if steps > LEG_STEPS:
                continue
            gain = len(footprint(*goal)-known)
            best = max(((distance((x,z),p)-distance(goal,p))*c*n for p,c,n in clusters), default=0)
            boost,label,penalty = self.land.adjustment(center,goal,hints)
            if not gain and best <= 0 and not boost:
                # Permit crossing previously surveyed ground toward a new frontier.
                projected = (2*goal[0]-x, 2*goal[1]-z)
                gain = len(footprint(*projected)-known)/5
                if not gain:
                    continue
            # Avoid looping back for a thin strip of new cells near the origin.
            progress = distance(goal,start) - distance((x,z),start)
            if not boost and best <= 0 and progress <= 0 and gain < 11:
                continue
            benefit = gain/WOOD["coverage_divisor"] + WOOD["cluster_weight"]*max(0,best) + WOOD["progress_weight"]*max(0,progress)
            score = Estimate(steps, WOOD["travel_effort"], 0, benefit+boost).cost()*penalty
            reason = "possible wood cluster" if best > 0 else "unexplored terrain"
            choices.append((score, -gain, goal, path, label if boost>max(0,WOOD["cluster_weight"]*best) else reason))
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
                if len(path)>LEG_STEPS+1 and len(footprint(a,b)-known)>=11:
                    for endpoint in reversed(path[1:LEG_STEPS+1]):
                        if (endpoint[0],y,endpoint[1]) in self.visited:
                            continue
                        try:
                            leg = route(sample,endpoint)
                        except ValueError:
                            continue
                        if len(leg)<=LEG_STEPS+1:
                            return leg, "mapped route to unexplored terrain"
                if len(path)>30:
                    continue
                for q in ((a+1,b),(a-1,b),(a,b+1),(a,b-1)):
                    if q not in reached and seen.get(q)==".":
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
            if name not in TREE_LOGS or log.get("depleted") or log.get("obstructed") or p in self.rejected:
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
            matching = stock.get(name,0) or stock.get(name.removesuffix("_log")+"_planks",0)
            estimate = Estimate(len(path)-1, WOOD["matching_effort"] if matching else WOOD["other_effort"], WOOD["elevation_risk"]*changes + WOOD["overhead_risk"]*high,
                                1 if high or log.get("gap") else 2, pickup=WOOD["overhead_pickup"] if high else WOOD["normal_pickup"])
            choices.append((estimate.cost(), p, log, path if high else None))
        return sorted(choices, key=lambda row: row[:2])


def history(config):
    search = WoodSearch()
    path = Path.home()/".local/state/ai_agents/sessions.jsonl"
    if not path.exists():
        return search
    scope = {k: config[k] for k in ("host","port","world","version","username")}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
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
    search.land.previous = None
    search.visited.clear()
    search.origin = None
    return search
