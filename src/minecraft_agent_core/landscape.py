"""World-specific evidence for scouting. Samples are weak preferences, never routes."""
from collections import Counter
from math import atan2, hypot, pi


from minecraft_knowledge.vanilla import DEFAULT


def potential(name, land):
    return next((score for token, score in land["biome_potential"].items()
                 if name and token in name), 0)


def sector(a,b):
    return round(4*atan2(b[-1]-a[-1],b[0]-a[0])/pi)%8


class Landscape:
    def __init__(self, knowledge=None):
        knowledge = knowledge or DEFAULT
        self.rules, self.logs = knowledge.policy["landscape"], knowledge.blocks["log"]
        self.dry = Counter()
        self.productive = Counter()
        self.previous = None
        self.remnants = {}
        self.crowns = set()
        self.sightings = {}
        self.climbs = 0

    def observe(self,scan):
        center = tuple(scan["survey"]["center"])
        x,y,z = center
        live = scan.get("landscape") or {}
        for h in live.get("samples", []):
            self.sightings[(h["x"],h["z"])] = h["name"]
        # Old surveys can suggest a return, but never authorize a cut.
        crown = set()
        for clue in scan.get("clues", []):
            a,b,c = clue["position"]
            if clue["name"] in self.logs and 3 <= b-y <= 5:
                crown.add((a,c,clue["name"]))
        # Store the viewing floor, so a fresh sweep can retire outdated hints.
        self.crowns = {p for p in self.crowns
                       if p[1] != y or max(abs(p[0]-x), abs(p[2]-z)) > 5}
        if "columns" in scan:
            for h in scan["columns"] + scan.get("overhead", []):
                a, _, c = h["position"]
                self.crowns.add((a,y,c))
        else:
            # Older surveys recorded canopy clues without checking the drop.
            for a,c,_ in crown:
                if (max(abs(a-x),abs(c-z)) <= 5 and
                        scan["survey"]["rows"][c-z+5][a-x+5] in ".p"):
                    self.crowns.add((a,y,c))
        logs = scan["logs"]
        for p in list(self.remnants):
            if p[1]==y and max(abs(p[0]-x),abs(p[2]-z))<=5:
                self.remnants.pop(p)
        for h in logs:
            a,b,c = h["position"]
            if h.get("remnant") or (not live and h.get("depleted") and
                                     (a,c,h["name"]) in crown):
                self.remnants[a,b,c] = h["name"]
        if self.previous and 0 < hypot(x-self.previous[0],z-self.previous[2]) <= 5:
            key = self.key(self.previous,center)
            available = any(not (h.get("depleted") or h.get("obstructed")) for h in logs)
            counter = self.productive if available or scan.get("overhead") else self.dry
            counter[key] += 1
        self.previous = center

    def key(self,a,b):
        size = self.rules["region_size"]
        return a[0]//size,a[-1]//size,sector(a,b)

    def hints(self,center,live):
        land, reach = self.rules, self.rules["memory_range"]
        here = potential(live.get("biome"), land)
        for (a,c),name in self.sightings.items():
            d = hypot(a-center[0],c-center[-1])
            score = potential(name, land)
            if 3 <= d <= reach and score > max(0,here):
                yield (a,c), (score-here)*land["biome_weight"], f"biome toward {name}"
        for a,y,c in sorted(self.crowns):
            if y == center[1] and 5 < hypot(a-center[0],c-center[2]) <= reach:
                yield (a,c), land["crown_weight"], "remembered overhead log"
        for p in self.remnants:
            d = hypot(p[0]-center[0],p[2]-center[2])
            if abs(p[1]-center[1])<=1 and (p[1]!=center[1] or d>5) and 0 < d <= reach:
                yield (p[0],p[2]), land["remnant_weight"], "remembered stump and crown"

    def adjustment(self,center,goal,hints):
        key = self.key(center,goal)
        misses = max(0,self.dry[key]-self.productive[key])
        gain, reason = 0, None
        for (a,c),weight,label in hints:
            closer = hypot(a-center[0],c-center[2]) - hypot(a-goal[0],c-goal[1])
            if closer*weight > gain:
                gain, reason = closer*weight, label
        return max(0,gain), reason, 1+min(self.rules["miss_cap"],misses)*self.rules["miss_weight"]
