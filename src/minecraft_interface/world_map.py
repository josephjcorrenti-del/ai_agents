"""Reconstruct level maps and preview routes from the local session log."""
import argparse
from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path

from .observations import block
from .plan import directions, grid_route
from .player import ROOT, validate
from .survey import valid_survey


@dataclass
class Level:
    terrain: dict = field(default_factory=dict)
    observed: dict = field(default_factory=dict)
    surveys: int = 0
    changes: int = 0
    discoveries: int = 0

    def merge(self, sample, stamp):
        x, _, z = sample["center"]
        self.surveys += 1
        self.merge_rows(x-5,z-5,sample["rows"],stamp)

    def merge_rows(self,x,z,rows,stamp):
        for j, row in enumerate(rows):
            for i, value in enumerate(row):
                point = x + i, z + j
                old = self.terrain.get(point, "?")
                if old == "?" and value != "?":
                    self.discoveries += 1
                elif old != value and value != "?":
                    self.changes += 1
                self.terrain[point] = value
                self.observed[point] = stamp


def merge_chunk(level, sample, center, stamp):
    if not isinstance(sample, dict):
        return
    x,y,z = center
    origin = [x//16*16,y,z//16*16]
    rows = sample.get("rows")
    if sample.get("origin") == origin and isinstance(rows,list) and len(rows)==16 and all(
            isinstance(r,str) and len(r)==16 and set(r)<=set(".p+-v#~!?") for r in rows):
        level.merge_rows(origin[0],origin[2],rows,stamp)


def rebuild(log, config, dimension):
    expected = {k: config[k] for k in ("host", "port", "version", "world", "username")}
    expected["dimension"] = dimension
    levels = {}
    scans = Counter()
    last = None
    for line in log:
        try:
            record = json.loads(line)
            scope = record["observation"]["scope"]
            if any(scope[k] != v for k, v in expected.items()):
                continue
            stamp = record["timestamp"]
            position = scope["position"]
            location = block(position)
            if location is None or not isinstance(stamp, str):
                continue
            if record.get("failure") == "death":
                last = None
                continue
            moving = record["action"] in ("navigate", "walk", "up", "down")
            if record["passed"] is not True:
                if moving:
                    last = None
                continue
            if record["action"] in ("survey", "resources") or (
                    record["action"] == "confirm-harvest" and "survey" in record):
                source = record["resources"] if record["action"] == "resources" else record
                sample = source["survey"]
                if not valid_survey(sample, position):
                    continue
                level = levels.setdefault(location[1], Level())
                level.merge(sample, stamp)
                merge_chunk(level, source.get("chunkSurvey"), location, stamp)
            scans[location] += 1
            if moving:
                position = record.get("arrival")
            last = block(position), stamp
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    if not last or last[0] is None:
        raise ValueError("No confirmed starting block. Inspect or survey first.")
    (x, y, z), stamp = last
    if y not in levels:
        raise ValueError("No survey at this height. Survey first.")
    return levels[y], (x, y, z), stamp, scans[x, y, z]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=int, nargs=2, metavar=("X", "Z"))
    parser.add_argument("--from-block", type=int, nargs=2, metavar=("X", "Z"),
                        help="Preview from a different mapped block on this level")
    parser.add_argument("--dimension", default="overworld")
    parser.add_argument("--config", type=Path, default=ROOT / "config/mint.json")
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text())
        validate(config)
        with (Path.home() / ".local/state/ai_agents/sessions.jsonl").open() as log:
            level, (x, y, z), stamp, count = rebuild(log, config, args.dimension)
        print(f"Offline {config['world']} / {args.dimension} at Y={y}")
        print(f"Last recorded block ({x}, {y}, {z}) at {stamp}. Scans here: {count}")
        print(f"{level.surveys} surveys, {len(level.terrain)} distinct cells, "
              f"{level.discoveries} newly resolved, {level.changes} classification changes")
        if args.plan:
            start = tuple(args.from_block) if args.from_block else (x, z)
            print(f"From {start} to {tuple(args.plan)}")
            path = grid_route(level.terrain, start, tuple(args.plan))
            print(f"Preview only. {len(path)-1} steps. {directions(path) or 'Already there.'}")
            print("Oldest route observation:", min(level.observed[p] for p in path))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Map unavailable: {exc}\n")


if __name__ == "__main__":
    main()
