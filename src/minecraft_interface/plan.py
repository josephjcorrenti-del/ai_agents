"""Preview a level route from a saved survey without contacting Minecraft."""
import argparse
import heapq
import json
from itertools import groupby
from pathlib import Path

from .player import DIRECTIONS, ROOT, validate
from .survey import valid_survey


def latest_survey(path, config, dimension):
    expected = {k: config[k] for k in ("host", "port", "version", "world", "username")}
    expected["dimension"] = dimension
    latest = None
    with path.open(encoding="utf-8") as log:
        for line in log:
            try:
                record = json.loads(line)
                if record["action"] != "survey" or record["passed"] is not True:
                    continue
                scope = record["observation"]["scope"]
                if any(scope[k] != value for k, value in expected.items()):
                    continue
                if valid_survey(record["survey"], scope["position"]):
                    latest = record["timestamp"], record["survey"]
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
    if latest is None:
        raise ValueError("No matching survey. Run python -m minecraft_interface.player survey first.")
    return latest


def route(sample, goal):
    """A* on cardinal neighbors. Return world X/Z pairs including both endpoints."""
    x, _, z = sample["center"]
    start = (x, z)
    terrain = {(x + col - 5, z + row - 5): cell
               for row, line in enumerate(sample["rows"]) for col, cell in enumerate(line)}
    return grid_route(terrain, start, goal)


def grid_route(terrain, start, goal):
    """Find a level route through known cells in a sparse X/Z map."""
    if start not in terrain:
        raise ValueError("Start outside surveyed terrain")
    if goal not in terrain:
        raise ValueError("Target outside the saved survey")
    for label, point in (("Start", start), ("Target", goal)):
        if terrain[point] != ".":
            raise ValueError(f"{label} excluded by level-only policy ({terrain[point]})")

    def distance(point):
        return abs(goal[0] - point[0]) + abs(goal[1] - point[1])

    queue = [(distance(start), 0, start)]
    cost = {start: 0}
    parent = {}
    while queue:
        _, steps, point = heapq.heappop(queue)
        if steps != cost[point]:
            continue
        if point == goal:
            path = [point]
            while path[-1] != start:
                path.append(parent[path[-1]])
            return path[::-1]
        for dx, dz in DIRECTIONS.values():
            neighbor = point[0] + dx, point[1] + dz
            if terrain.get(neighbor) != "." or steps + 1 >= cost.get(neighbor, float("inf")):
                continue
            parent[neighbor] = point
            cost[neighbor] = steps + 1
            heapq.heappush(queue, (steps + 1 + distance(neighbor), steps + 1, neighbor))
    raise ValueError("No level route within this survey")


def directions(path):
    names = {offset: name for name, offset in DIRECTIONS.items()}
    moves = (names[b[0] - a[0], b[1] - a[1]] for a, b in zip(path, path[1:]))
    return ", ".join(f"{name} {len(list(group))}" for name, group in groupby(moves))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("x", type=int)
    parser.add_argument("z", type=int)
    parser.add_argument("--dimension", default="overworld")
    parser.add_argument("--config", type=Path, default=ROOT / "config/mint.json")
    args = parser.parse_args()
    log = Path.home() / ".local/state/ai_agents/sessions.jsonl"
    try:
        config = json.loads(args.config.read_text())
        validate(config)
        stamp, sample = latest_survey(log, config, args.dimension)
        print(f"Offline preview for {config['world']} / {args.dimension} from {stamp}")
        print(f"Survey center {sample['center']}, target X/Z ({args.x}, {args.z})")
        path = route(sample, (args.x, args.z))
        print(f"{len(path)-1} steps. {directions(path) or 'Already at target block.'}")
        print("No movement. Live clearance and player footprint remain unchecked.")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Plan unavailable: {exc}\n")


if __name__ == "__main__":
    main()


def detour(plan, events, stamp):
    """Only a stopped adapter at a verified waypoint may request one alternate."""

    if "retry_of" in plan or [e["event"] for e in events] != ["login", "ready", "end"]:
        return None
    ready, result = events[1], events[2]["result"]
    if result.get("failure") != "terrain-obstruction" or ready.get("dimension") != "overworld":
        return None
    completed = result.get("completed")
    original = plan["path"]
    if type(completed) is not int or not 0 <= completed < len(original) - 1:
        return None
    state = result["state"]
    sample = result["survey"]
    if (state["health"] < ready["state"]["health"] or state["health"] <= 0
            or not valid_survey(sample, state["position"])):
        return None
    x, y, z = sample["center"]
    if (x, z) != tuple(original[completed]) or y != plan["y"] or state["position"][1] != y:
        return None
    try:
        alternate = route(sample, tuple(original[-1]))
    except ValueError:
        return None
    remaining = [tuple(p) for p in original[completed:]]
    if alternate == remaining or completed + len(alternate) - 1 > 10:
        return None
    return dict(path=alternate, y=y, survey_time=stamp, retry_of=plan["survey_time"],
                minimumHealth=state["health"], prior_steps=completed)
