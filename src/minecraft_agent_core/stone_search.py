"""Bounded level exploration for a verified mining approach."""
from ai_agent_core.choice import rank
from ai_agent_core.task_core import TaskBlocked
from .explore import next_route, footprint
from .gather import mining_plan
from minecraft_knowledge.vanilla import DEFAULT


class StoneSearch:
    def __init__(self, command, limit=None, memory=None, minimum_legs=0, *, item=None, extended=None, knowledge=None):
        self.knowledge, self.item = knowledge or DEFAULT, item
        full = self.knowledge.policy["methods"].get("search", {}).get("legs", 12)
        limit = full if limit is None else limit
        # Extended legs use fresh chunk geometry instead of the local survey.
        self.extended = limit < full if extended is None else extended
        self.command = command
        self.memory = memory
        self.limit = limit
        self.minimum_legs = minimum_legs
        self.seen = set()
        self.visited = set()
        self.plan = None
        self.legs = 0
        self.found = self.finished = False

    async def step(self):
        if self.plan:
            await self.command("navigate", self.plan)
            self.plan = None
            self.legs += 1
            return "Stone search travel completed"
        _, events = await self.command("resources", {"sweep": True})
        scan = events[-1]["result"]
        try:
            mining_plan(scan, set(), self.item, self.knowledge)
        except TaskBlocked as exc:
            if exc.reason != "no_target":
                raise
        else:
            self.found = self.finished = True
            return "Reachable stone observed"
        x, y, z = scan["survey"]["center"]
        self.visited.add((x, z))
        if self.memory:
            origin, known = self.memory()
            if tuple(origin) != (x, y, z):
                raise TaskBlocked("Memory and live position disagree")
            self.seen.update(known)
        path = (chunk_route(scan, self.seen, self.knowledge) if self.extended else
                next_route(scan["survey"], self.seen, knowledge=self.knowledge))
        if not path and self.legs < self.minimum_legs:
            path = relocation_route(scan, self.visited, self.knowledge)
        self.seen.update(footprint(x, z))
        if self.legs >= self.limit or not path:
            if self.legs < self.minimum_legs:
                raise TaskBlocked("No reachable unvisited level destination in live survey")
            self.finished = True
            return "Stone search exhausted"
        if scan.get("daylight") is not True:
            raise TaskBlocked("Daylight required for stone search")
        self.plan = dict(path=path, y=y, daylightOnly=True,
                         minimumHealth=events[1]["state"]["health"], extended=self.extended)
        return f"Searching for stone toward {path[-1]}"


def chunk_route(scan, seen, knowledge=None):
    """Use fresh chunk geometry for longer level legs, never stale terrain."""
    policy = (knowledge or DEFAULT).policy
    from minecraft_interface.plan import LEVEL, grid_route
    from minecraft_interface.world_map import Level, merge_chunk
    sample = scan["survey"]
    x,y,z = sample["center"]
    level = Level()
    level.merge(sample, "live")
    merge_chunk(level, scan.get("chunkSurvey"), (x,y,z), "live")
    known = seen | set(level.terrain)
    options = []
    for goal, cell in level.terrain.items():
        distance = abs(goal[0]-x)+abs(goal[1]-z)
        if cell not in LEVEL or not 1 <= distance <= policy["exploration"]["chunk_distance"]:
            continue
        gain = len(footprint(*goal)-known)
        if not gain:
            continue
        try:
            path = grid_route(level.terrain,(x,z),goal)
        except ValueError:
            continue
        if len(path)<=policy["exploration"]["chunk_distance"]+1:
            options.append((rank(dict(coverage=-gain, steps=len(path)), policy["route_priorities"]["chunk"]),goal,path))
    return min(options)[-1] if options else next_route(sample,seen,knowledge=knowledge)


def relocation_route(scan, visited, knowledge=None):
    """A new work site need not reveal previously unknown terrain."""
    policy = (knowledge or DEFAULT).policy
    from minecraft_interface.plan import LEVEL, grid_route
    from minecraft_interface.world_map import Level, merge_chunk
    sample = scan["survey"]
    x, y, z = sample["center"]
    level = Level()
    level.merge(sample, "live")
    merge_chunk(level, scan.get("chunkSurvey"), (x,y,z), "live")
    options = []
    for goal, cell in level.terrain.items():
        distance = abs(goal[0]-x)+abs(goal[1]-z)
        if cell not in LEVEL or goal in visited or not 1 <= distance <= policy["exploration"]["chunk_distance"]:
            continue
        try:
            path = grid_route(level.terrain, (x,z), goal)
        except ValueError:
            continue
        if len(path) <= policy["exploration"]["chunk_distance"]+1:
            options.append((rank(dict(distance=-distance, steps=len(path)), policy["route_priorities"]["relocation"]), goal, path))
    return min(options)[-1] if options else None
