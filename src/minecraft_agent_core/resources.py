"""Validate a local resource scan and find level approaches without moving."""
from minecraft_knowledge.vanilla import DEFAULT
from .survey import valid_survey
from minecraft_knowledge.names import valid


def valid_scan(result, position, knowledge=None):
    knowledge = knowledge or DEFAULT
    loose = knowledge.gathered_by("raised")
    symbols = {(name, "+") for name in loose} | {(name, "p") for name in knowledge.blocks["surveyed_plant"]}
    sample = result.get("survey")
    if not valid_survey(sample, position):
        return False
    counts = result.get("surfaces")
    targets = result.get("targets")
    if not isinstance(counts, dict) or not isinstance(targets, list):
        return False
    if any(not valid(name) or type(n) is not int or n <= 0 for name, n in counts.items()):
        return False
    if sum(counts.values()) != sum(c in ".p+-" for row in sample["rows"] for c in row):
        return False
    x, y, z = sample["center"]
    if "mining" in result and not valid_mining(result["mining"], sample, knowledge):
        return False
    ground = result.get("ground", [])
    if not isinstance(ground, list) or len(ground) > 4:
        return False
    seen = set()
    for entry in ground:
        if not isinstance(entry, dict) or entry.get("name") not in loose:
            return False
        point = entry.get("position")
        if not isinstance(point, list) or len(point) != 3 or any(type(n) is not int for n in point):
            return False
        a, b, c = point
        if (b != y-1 or abs(a-x)+abs(c-z) != 1 or (a,c) in seen
                or sample["rows"][5+c-z][5+a-x] != "."):
            return False
        seen.add((a,c))
    for target in targets:
        point = target.get("position") if isinstance(target, dict) else None
        if not isinstance(point, list) or len(point) != 3 or any(type(n) is not int for n in point):
            return False
        a, b, c = point
        if b != y or not 0 < max(abs(a-x), abs(c-z)) <= 5 or (a, c) in seen:
            return False
        symbol = sample["rows"][c-z+5][a-x+5]
        if (target.get("name"), symbol) not in symbols:
            return False
        seen.add((a, c))
    return True


def approaches(result):
    from .routes import route

    options = []
    for target in result["targets"]:
        x, _, z = target["position"]
        paths = []
        for adjacent in ((x-1, z), (x+1, z), (x, z-1), (x, z+1)):
            try:
                path = route(result["survey"], adjacent)
            except ValueError:
                continue
            if len(path) <= 11:
                paths.append(path)
        if paths:
            best = min(paths, key=len)
            options.append(dict(target, approach=best[-1], steps=len(best)-1))
    return sorted(options, key=lambda item: (item["steps"], item["name"], item["position"]))


def display_resources(result, knowledge=None):
    knowledge = knowledge or DEFAULT
    if "mining" in result:
        mining = result["mining"]
        print("Exposed stone candidates", len(mining["cuts"]), "Pickaxes", mining["tools"])
    display_local_geometry(result, knowledge)
    view = result.get("vision")
    if view:
        label = "Four-direction sweep starting at" if view.get("sweep") else "Forward view"
        print(f"{label}: {view['bearing']} degrees clockwise from north, "
              f"range {view['range']}, daylight {result.get('daylight')}")
        if result.get("landscape"):
            land = result["landscape"]
            nearby = sorted({p["name"] for p in land["samples"] if p["name"]!=land["biome"]})
            print("Current biome", land["biome"] or "unknown", "Other sampled biomes", nearby)
            for h in result["logs"]:
                if h.get("remnant"):
                    print("Stump with remaining crown", h["position"])
        if view.get("sweep"):
            for h in result.get("columns", []):
                print("Recheck from underneath before digging", h["position"])
            spent = sum(bool(h.get("depleted")) for h in result["logs"])
            blocked = sum(bool(h.get("obstructed")) for h in result["logs"])
            print(f"Wood scan found {spent} depleted trunks, {blocked} obstructed trunks "
                  f"and {len(result.get('overhead', []))} potential overhead cuts.")
        if view["incomplete"]:
            print("Some sight lines reached unloaded terrain.")
        for group in ("log", "leaves"):
            nearest = next((h for h in view["hits"] if h["name"] in knowledge.blocks[group]), None)
            if nearest:
                print(f"Visible {nearest['name']} at {nearest['position']}")
        if not view["hits"]:
            print("No wood or leaves detected in the sampled view.")
        print(f"Local square: {len(result['logs'])} foot-level logs, "
              f"{len(result['clues'])} canopy columns")
    print("Surface blocks:", result["surfaces"])
    for entry in result.get("ground", []):
        print(f"Adjacent ground {entry['name']} at {entry['position']}")
    options = approaches(result)
    print(f"{len(result['targets'])} candidates, {len(options)} with a level approach.")
    for name in sorted({item["name"] for item in options}):
        nearest = next((item for item in options if item["name"] == name), None)
        if nearest:
            print(f"{name} at {nearest['position']}, approach X/Z {nearest['approach']}, "
                  f"{nearest['steps']} steps")
    print("Preview only. Reach, safety and drops are unverified.")


def display_local_geometry(result, knowledge=None):
    knowledge = knowledge or DEFAULT
    sources = {knowledge.gather[item]["source"] for item in knowledge.gathered_by("mine")}
    for layer in result.get("localLayers", []):
        print(f"Local Y={layer['y']} (north up, east right)")
        for row in layer["rows"]:
            print(" | ".join(row))
    for candidate in result.get("mining", {}).get("adjacent", []):
        if candidate["block"] in sources:
            print("Adjacent", candidate["block"], candidate)


def count(state, name="red_sand"):
    return sum(i["count"] for i in state["inventory"] if i["name"] == name)


def valid_mining(report, sample, knowledge=None):
    supported = {name for names in (knowledge or DEFAULT).tools.values() for name in names}
    if not isinstance(report, dict):
        return False
    tools, cuts = report.get("tools"), report.get("cuts")
    if not isinstance(tools, list) or not isinstance(cuts, list) or len(cuts) > 129:
        return False
    for tool in tools:
        if (not isinstance(tool, dict) or tool.get("name") not in supported
                or type(tool.get("remaining")) is not int or tool["remaining"] < 1):
            return False
    x,y,z = sample["center"]
    for cut in cuts:
        if not isinstance(cut, dict) or type(cut.get("ground")) is not bool:
            return False
        point, stands = cut.get("position"), cut.get("stands")
        if (not isinstance(point, list) or len(point) != 3 or any(type(v) is not int for v in point)
                or not isinstance(stands, list) or not 1 <= len(stands) <= 4):
            return False
        a,b,c = point
        if cut.get("side") is True:
            if cut["ground"] or b not in (y,y+1) or abs(a-x)+abs(c-z)!=1 or stands != [[x,z]]:
                return False
            continue
        if (max(abs(a-x),abs(c-z)) > 5 or b != y-int(cut["ground"])
                or sample["rows"][5+c-z][5+a-x] != ("." if cut["ground"] else "+")):
            return False
        for pair in stands:
            if not isinstance(pair,list) or len(pair)!=2 or any(type(v) is not int for v in pair):
                return False
            u,v = pair
            if (max(abs(u-x),abs(v-z)) > 5 or abs(u-a)+abs(v-c) != 1
                    or sample["rows"][5+v-z][5+u-x] != "."):
                return False
    return True
