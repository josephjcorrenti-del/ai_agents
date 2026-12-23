"""Bounded scouting. Memory ranks destinations, live terrain authorizes travel."""
from pathlib import Path

from ai_agent_core.task_core import Task, TaskBlocked, TaskRun
from minecraft_interface.plan import route
from minecraft_interface.world_map import rebuild
from .supplies import supported_logs
from .recall import visible_trunk

from minecraft_knowledge.vanilla import DEFAULT

from ai_agent_core.choice import rank


def remembered_cells(config):
    # The player records the fresh scan before returning control to this task.
    path = Path.home() / ".local/state/ai_agents/sessions.jsonl"
    with path.open(encoding="utf-8") as log:
        level, center, *_ = rebuild(log, config, "overworld")
    from minecraft_knowledge.chunks import ChunkPolicy, active_cells
    return center, active_cells(level.terrain, (center[0], center[2]),
                                ChunkPolicy(**config.get("chunk_memory", {})))


def footprint(x, z):
    return {(x + dx, z + dz) for dx in range(-5, 6) for dz in range(-5, 6)}


def clue_score(sample, clues, goal, knowledge=None):
    """Reward getting closer to nearby elevated wood, then foliage."""
    knowledge = knowledge or DEFAULT
    rules, blocks = knowledge.policy["exploration"], knowledge.blocks
    x, y, z = sample["center"]
    best = 0
    for clue in clues:
        name = clue["name"]
        a, b, c = clue["position"]
        if (any(type(n) is not int for n in (a, b, c)) or
                not rules["clue_min_y"] <= b-y <= rules["clue_max_y"] or max(abs(a-x), abs(c-z)) > rules["clue_range"]):
            continue
        weight = rules["log_weight"] if name in blocks["log"] else rules["leaf_weight"] if name in blocks["leaves"] else 0
        closer = abs(a-x) + abs(c-z) - abs(a-goal[0]) - abs(c-goal[1])
        best = max(best, weight * closer)
    return best


def next_route(sample, seen, clues=(), knowledge=None):
    """Rank routes that reveal new terrain by the configured exploration priorities."""
    knowledge = knowledge or DEFAULT
    steps, order = knowledge.policy["leg_steps"], knowledge.policy["route_priorities"]["explore"]
    x, _, z = sample["center"]
    known = seen | footprint(x, z)
    options = []
    for goal in footprint(x, z):
        if abs(goal[0] - x) + abs(goal[1] - z) > steps:
            continue
        gain = len(footprint(*goal) - known)
        if not gain:
            continue
        try:
            path = route(sample, goal)
        except ValueError:
            continue
        if len(path) <= steps + 1:
            metrics = dict(clue=-clue_score(sample, clues, goal, knowledge), coverage=-gain, steps=len(path))
            options.append((rank(metrics, order), goal, path))
    return min(options)[-1] if options else None


def refused(events):
    """True when the live check rejected a route before the first step."""
    result = events[-1].get("result", {}) if events else {}
    return result.get("failure") == "terrain-obstruction" and result.get("completed") == 0


class Explore:
    def __init__(self, command, memory, detect=None, *, round_trip=False, search=None, limit=None, knowledge=None):
        self.knowledge = knowledge or DEFAULT
        short = self.knowledge.policy["scout_legs"]
        self.limit = limit = short if limit is None else limit
        self.vertical = limit > short and not round_trip
        self.move_action = "navigate"
        self.search = search
        self.command = command
        self.memory = memory
        self.detect = detect or (lambda scan: supported_logs(scan, self.knowledge))
        self.plan = None
        self.expected = None
        self.health = None
        self.legs = 0
        self.home = None
        self.return_paths = []
        self.round_trip = round_trip
        self.return_index = 0
        self.finished = False
        self.report = None
        objective = "Report local log sightings"
        budget = 2 * limit + 1
        if round_trip:
            objective += " and return to the starting block"
            budget += 2 * limit
        self.actions = {"resources","navigate"}
        if self.vertical:
            self.actions.update({"up","down"})
        self.run = TaskRun(Task(objective, frozenset(self.actions), budget))

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.finished,
                                      capabilities=self.actions)

    async def step(self):
        action = self.move_action if self.plan else "resources"
        try:
            passed, events = await self.command(action, self.plan if self.plan or not self.search else {"sweep": True})
            blocked = not passed and refused(events)
        except TaskBlocked as exc:
            if exc.reason != "obstructed":
                raise
            blocked = True
        if blocked and self.search and action == "navigate" and self.report is None:
            return self.abandon()
        if blocked:
            raise TaskBlocked("Route obstructed before departure. No movement", "obstructed")
        if not passed and events and events[-1].get("result", {}).get("failure") == "daylight-required":
            raise TaskBlocked("Daylight changed before departure. No movement started")
        if not passed:
            raise RuntimeError(f"{action} failed. No further travel")
        ready, result = events[1], events[-1]["result"]
        if ready["dimension"] != "overworld":
            raise RuntimeError("Wrong dimension")
        health = ready["state"]["health"]
        if health <= 0 or (self.health is not None and health < self.health):
            raise RuntimeError("Health dropped")
        self.health = health
        if self.plan:
            if result["state"]["health"] < health:
                raise RuntimeError("Health dropped during travel")
            if action in ("up","down"):
                self.expected = self.plan["landing"]
                self.search.land.climbs += 1
                self.legs += 1
                self.search.legs += 1
                self.move_action = "navigate"
                self.plan = None
                return f"Scout {action} completed. Verify {self.expected} with a fresh scan"
            x, z = self.plan["path"][-1]
            self.expected = (x, self.plan["y"], z)
            if self.report is not None:
                self.plan = None
                self.return_index += 1
                return "Return leg finished. Checking arrival with a fresh scan"
            self.return_paths.insert(0, self.plan["path"][::-1])
            self.legs += 1
            if self.search:
                self.search.legs += 1
            self.plan = None
            return f"Travel leg {self.legs} finished. Checking arrival with a fresh scan"

        sample = result["survey"]
        center = tuple(sample["center"])
        if self.expected and center != self.expected:
            raise RuntimeError("Arrival mismatch")
        if self.home is None:
            self.home = center
        if self.report is not None:
            return self.prepare_return(center)
        view = result.get("vision")
        if not view:
            raise RuntimeError("Missing camera heading")
        if self.search:
            self.search.observe(result)
        if view:
            # Local block data verifies a visible target, never reveals one behind us.
            visible = {(h["name"], tuple(h["position"])) for h in view["hits"]}
            result = dict(result, logs=[h for h in result["logs"]
                          if visible_trunk(h, visible, self.knowledge) and not (self.search and (h.get("depleted") or h.get("obstructed")))])
        hits = self.detect(result)
        if hits:
            self.report = f"Observed {hits[0]['name']} at {hits[0]['position']}. Origin and reach unverified"
        elif (self.search.legs >= self.limit if self.search else self.legs >= self.limit):
            self.report = "No supported log observed. Travel budget reached"
        else:
            origin, seen = self.memory()
            if origin != center:
                raise RuntimeError("Memory and live position disagree")
            clues = view["hits"]
            if self.search:
                path, reason = self.search.choose_route(result, seen, elevation=self.vertical)
            else:
                path = next_route(sample, set(seen), clues, self.knowledge)
                reason = "canopy clue" if path and clue_score(sample, clues, path[-1], self.knowledge) else "new coverage"
            if path:
                if result.get("daylight") is not True:
                    raise TaskBlocked("Daylight unconfirmed. No outbound movement")
                x,y,z = center
                a,c = path[-1]
                cell = sample["rows"][5+c-z][5+a-x]
                if self.vertical and cell in ("+","-"):
                    from minecraft_interface.player import DIRECTIONS
                    direction = next(d for d,v in DIRECTIONS.items() if v==(a-x,c-z))
                    self.move_action = "up" if cell=="+" else "down"
                    landing = (a,y+(1 if cell=="+" else -1),c)
                    self.plan = dict(direction=direction,start=center,landing=landing,
                                     minimumHealth=health,daylightOnly=True)
                    return f"Scout {self.move_action} {direction} to {landing} for {reason}"
                self.plan = dict(path=path, y=center[1], minimumHealth=health, daylightOnly=True)
                return f"Scanned {center}. Selected {path[-1]} in {len(path)-1} steps for {reason}"
            self.report = "No supported log observed. No level route to new coverage"
        if self.round_trip:
            return self.report + ". " + self.prepare_return(center)
        self.finished = True
        return self.report

    def abandon(self):
        """Give up one destination without moving. It still spends a travel leg."""
        (x, z), y = self.plan["path"][-1], self.plan["y"]
        self.search.visited.add((x, y, z))
        self.legs += 1
        self.search.legs += 1
        self.plan = None
        return f"Route to {(x, z)} obstructed before departure. Choosing another"

    def prepare_return(self, center):
        """Replay only completed legs. The adapter preflights each reversed path."""
        if self.return_index == len(self.return_paths):
            if center != self.home:
                raise RuntimeError("Return ended away from home")
            self.finished = True
            return f"Confirmed starting block {center}"
        path = self.return_paths[self.return_index]
        if center != (path[0][0], self.home[1], path[0][1]):
            raise RuntimeError("Return start mismatch")
        self.plan = dict(path=path, y=center[1], minimumHealth=self.health)
        return f"Checking return path to {path[-1]}"


class SessionTerrain:
    def __init__(self, config):
        self.config = config
        self.level = self.center = None

    def observe(self, events):
        from minecraft_interface.world_map import Level, merge_chunk
        from datetime import datetime, timezone
        result = events[-1]["result"]
        sample = result.get("survey")
        if not sample or "chunkSurvey" not in result:
            return
        center = tuple(sample["center"])
        if self.level is None or self.center[1] != center[1]:
            path = Path.home() / ".local/state/ai_agents/sessions.jsonl"
            with path.open(encoding="utf-8") as log:
                self.level, _, *_ = rebuild(log,self.config,"overworld")
        else:
            stamp = datetime.now(timezone.utc).isoformat()
            self.level.merge(sample,stamp)
            merge_chunk(self.level,result["chunkSurvey"],center,stamp)
        self.center = center

    def __call__(self):
        if self.level is None:
            return remembered_cells(self.config)
        from minecraft_knowledge.chunks import ChunkPolicy, active_cells
        return self.center, active_cells(self.level.terrain,(self.center[0],self.center[2]),ChunkPolicy(**self.config.get("chunk_memory",{})))
