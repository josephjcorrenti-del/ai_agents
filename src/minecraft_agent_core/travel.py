"""Offline travel exercise. No adapter calls or changes to the session log."""
from minecraft_interface.configuration import arguments, from_args
import argparse
import asyncio
import json
from pathlib import Path

from ai_agent_core.task_core import Retryable, State, Task, TaskRun
from minecraft_interface.plan import LEVEL, grid_route
from minecraft_interface.player import ROOT, validate
from minecraft_interface.world_map import rebuild


class SimulatedTravel:
    """A separate grid represents the surroundings. Only the current map is planned on."""
    def __init__(self, terrain, start, goal, obstruction=None):
        self.known = dict(terrain)
        self.world = dict(terrain)
        if obstruction is not None:
            if obstruction == start or terrain.get(obstruction) not in tuple(LEVEL):
                raise ValueError("Use a level obstruction away from the start")
            self.world[obstruction] = "#"
        self.position = start
        self.goal = goal
        self.path = []

    def arrived(self):
        return self.position == self.goal

    async def step(self):
        if not self.path:
            route = grid_route(self.known, self.position, self.goal)
            self.path = list(reversed(route[1:]))
        target = self.path.pop()
        if self.world.get(target) not in tuple(LEVEL):
            self.known[target] = self.world.get(target, "?")
            self.path.clear()
            raise Retryable(f"Obstruction at {target}. Replan from {self.position}")
        if sum(abs(a-b) for a, b in zip(self.position, target)) != 1:
            raise ValueError("Invalid movement")
        self.position = target
        return f"Moved to {target}"


async def simulate(trip, run):
    try:
        return await run.execute(trip.step, trip.arrived, capabilities={"level-travel"})
    finally:
        for event in run.history:
            print(f"{event.step:2} {event.state.value:10} {event.detail}")
        print(f"Simulated final block {trip.position}. Retries used: {run.retries}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("x", type=int)
    parser.add_argument("z", type=int)
    parser.add_argument("--obstacle", nargs=2, type=int, metavar=("X", "Z"))
    arguments(parser)
    args = parser.parse_args()
    try:
        config = from_args(args)
        validate(config)
        with (Path.home() / ".local/state/ai_agents/sessions.jsonl").open() as log:
            level, (x, y, z), stamp, _ = rebuild(log, config, "overworld")
        goal = args.x, args.z
        obstacle = tuple(args.obstacle) if args.obstacle else None
        trip = SimulatedTravel(level.terrain, (x, z), goal, obstacle)
        run = TaskRun(Task(f"Reach {goal}", frozenset({"level-travel"}), 10, max_retries=1))
        print(f"Offline simulation {run.id} on {config['world']} Y={y} from {stamp}")
        return 0 if asyncio.run(simulate(trip, run)) == State.SUCCEEDED else 1
    except (OSError, ValueError) as error:
        parser.exit(1, f"Simulation stopped: {error}\n")
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
