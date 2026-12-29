"""Reconstruct level maps from the local session log."""
import json
from collections import Counter
from dataclasses import dataclass, field, replace

from ai_agent_core.state import follow

from .observations import block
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


def gather(log, config, dimension, memory):
    """Put what the log tells into `memory`: maps by height, how often each block was looked at from, and where he was last."""
    expected = {k: config[k] for k in ("host", "port", "version", "world", "username")}
    expected["dimension"] = dimension
    levels, scans, last = memory["levels"], memory["scans"], memory["last"]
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
    memory["last"] = last


def blank():
    return dict(levels={}, scans=Counter(), last=None)


def rebuild(log, config, dimension):
    memory = blank()
    gather(log, config, dimension, memory)
    return standing(memory)


def remembered(path, config, dimension):
    """The same from a log that this session has read before. The map is a copy, to go on with."""
    who = tuple(config[k] for k in ("host", "port", "version", "world", "username"))
    memory = follow(path, ("map", dimension, *who), blank, lambda known, lines: gather(lines, config, dimension, known))
    level, *rest = standing(memory)
    return replace(level, terrain=dict(level.terrain), observed=dict(level.observed)), *rest


def standing(memory):
    """The map at the height where he was last, that place, when it was and how often he looked from there."""
    levels, scans, last = memory["levels"], memory["scans"], memory["last"]
    if not last or last[0] is None:
        raise ValueError("No confirmed starting block. Inspect or survey first.")
    (x, y, z), stamp = last
    if y not in levels:
        raise ValueError("No survey at this height. Survey first.")
    return levels[y], (x, y, z), stamp, scans[x, y, z]
