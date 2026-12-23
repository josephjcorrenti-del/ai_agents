"""Recall a previously seen log and revisit its observation point."""
import json
from dataclasses import dataclass
from pathlib import Path

from ai_agent_core.task_core import Task, TaskBlocked, TaskRun
from minecraft_interface.plan import route
from minecraft_interface.resources import valid_scan
from minecraft_knowledge.vanilla import DEFAULT, knowledge_for
from .supplies import supported_logs


@dataclass(frozen=True)
class Sighting:
    name: str
    position: tuple
    viewpoint: tuple
    timestamp: str


def visible_trunk(item, visible, knowledge=None):
    logs = (knowledge or DEFAULT).blocks["log"]
    name = item["name"]
    x, y, z = item["position"]
    return ((name, (x, y, z)) in visible or
            (name in logs and item.get("gap") is True and (name, (x, y+2, z)) in visible))


def visible_logs(scan, knowledge=None):
    visible = {(item["name"], tuple(item["position"])) for item in scan["vision"]["hits"]}
    return {(item["name"], tuple(item["position"])) for item in supported_logs(scan, knowledge)
            if visible_trunk(item, visible, knowledge)}


def recall(lines, config):
    scope = {key: config[key] for key in ("host", "port", "username", "world", "version")}
    scope["dimension"] = "overworld"
    known, knowledge = {}, knowledge_for(config)
    for line in lines:
        try:
            record = json.loads(line)
            if record["passed"] is not True:
                continue
            identity = record["observation"]["scope"]
            if any(identity[k] != v for k, v in scope.items()):
                continue
            if record["action"] == "confirm-harvest":
                known.pop(tuple(record["plan"]["target"]), None)
                continue
            if record["action"] != "resources":
                continue
            scan = record["resources"]
            if not valid_scan(scan, identity["position"], knowledge):
                continue
            hits = visible_logs(scan, knowledge)
            stamp = record["timestamp"]
            sample = scan["survey"]
            x, y, z = sample["center"]
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError):
            continue
        # Looking away or seeing an unknown column cannot disprove a sighting.
        for point in list(known):
            a, b, c = point
            if b == y and max(abs(a-x), abs(c-z)) <= 5:
                if sample["rows"][c-z+5][a-x+5] in ".p-v":
                    del known[point]
        for name, point in sorted(hits):
            known.pop(point, None)
            known[point] = Sighting(name, point, (x, y, z), stamp)
    if not known:
        raise ValueError("No confirmed local log sighting for this player and world")
    return next(reversed(known.values()))


def saved_log(config):
    with (Path.home() / ".local/state/ai_agents/sessions.jsonl").open() as lines:
        return recall(lines, config)


class Revisit:
    def __init__(self, command, memory, knowledge=None):
        self.knowledge = knowledge or DEFAULT
        self.command = command
        self.memory = memory
        self.target = None
        self.plan = None
        self.health = None
        self.done = False
        self.run = TaskRun(Task("Recheck a remembered log from its viewing block",
                                frozenset({"resources", "navigate"}), 3))

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.done,
                                      capabilities={"resources", "navigate"})

    async def step(self):
        if self.target is None:
            self.target = self.memory()
            print("Remembered", self.target)
        action = "navigate" if self.plan else "resources"
        passed, events = await self.command(action, self.plan)
        if not passed and events and events[-1].get("result", {}).get("failure") == "daylight-required":
            raise TaskBlocked("Daylight changed before departure. No movement started")
        if not passed:
            raise RuntimeError(f"{action} failed. Stopping recall")
        ready, result = events[1], events[-1]["result"]
        health = ready["state"]["health"]
        if ready["dimension"] != "overworld" or health <= 0 or (
                self.health is not None and health < self.health):
            raise RuntimeError("Dimension or health changed")
        if self.plan:
            if result["state"]["health"] < health:
                raise RuntimeError("Health dropped")
            self.plan = None
            return "Travel finished. Reconnecting to verify the block"

        sample = result["survey"]
        center = tuple(sample["center"])
        if center == self.target.viewpoint:
            if (self.target.name, self.target.position) not in visible_logs(result, self.knowledge):
                raise RuntimeError("Exact log unconfirmed. It may be hidden, behind us or gone")
            self.done = True
            return f"Confirmed {self.target.name} at {self.target.position} from {center}"
        if self.health is not None:
            raise RuntimeError("Arrival mismatch")
        x, y, z = self.target.viewpoint
        if center[1] != y:
            raise TaskBlocked("Viewing block is at a different elevation")
        if result.get("daylight") is not True:
            raise TaskBlocked("Daylight required. Retry revisit log after sunrise")
        path = route(sample, (x, z))
        limit = self.knowledge.policy["leg_steps"]
        if len(path) > limit + 1:
            raise RuntimeError(f"Viewing block beyond {limit}-step budget")
        self.health = health
        self.plan = dict(path=path, y=y, minimumHealth=health, daylightOnly=True)
        return f"Revisit {self.target.viewpoint} in {len(path)-1} steps"


if __name__ == "__main__":
    import argparse
    from minecraft_interface.configuration import arguments, from_args
    parser = argparse.ArgumentParser(description="Offline memory")
    arguments(parser)
    try:
        config = from_args(parser.parse_args())
        print("Offline memory:", saved_log(config))
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
