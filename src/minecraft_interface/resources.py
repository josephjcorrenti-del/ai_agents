"""Validate a local resource scan and find level approaches without moving."""
from .survey import valid_survey


def valid_scan(result, position):
    sample = result.get("survey")
    if not valid_survey(sample, position):
        return False
    counts = result.get("surfaces")
    targets = result.get("targets")
    if not isinstance(counts, dict) or not isinstance(targets, list):
        return False
    if any(not name.isidentifier() or type(n) is not int or n <= 0 for name, n in counts.items()):
        return False
    if sum(counts.values()) != sum(c in ".p+-" for row in sample["rows"] for c in row):
        return False
    x, y, z = sample["center"]
    ground = result.get("ground", [])
    if not isinstance(ground, list) or len(ground) > 4:
        return False
    seen = set()
    for entry in ground:
        if not isinstance(entry, dict) or entry.get("name") not in ("sand", "red_sand"):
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
        if (target.get("name"), symbol) not in (("dead_bush", "p"), ("red_sand", "+"), ("sand", "+")):
            return False
        seen.add((a, c))
    return True


def approaches(result):
    from .plan import route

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


def display_resources(result):
    view = result.get("vision")
    if view:
        print(f"Forward view: {view['bearing']} degrees clockwise from north, "
              f"range {view['range']}, daylight {result.get('daylight')}")
        if view["incomplete"]:
            print("Some sight lines reached unloaded terrain.")
        for suffix in ("_log", "_leaves"):
            nearest = next((h for h in view["hits"] if h["name"].endswith(suffix)), None)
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
    for name in ("dead_bush", "red_sand", "sand"):
        nearest = next((item for item in options if item["name"] == name), None)
        if nearest:
            print(f"{name} at {nearest['position']}, approach X/Z {nearest['approach']}, "
                  f"{nearest['steps']} steps")
    print("Preview only. Reach, safety and drops are unverified.")


def count(state, name="red_sand"):
    return sum(i["count"] for i in state["inventory"] if i["name"] == name)
