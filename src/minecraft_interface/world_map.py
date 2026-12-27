"""Reconstruct level maps and preview routes from the local session log."""
import argparse

from ai_agent_core.state import folder
from minecraft_agent_core.routes import directions, grid_route
from minecraft_agent_core.world_map import rebuild

from .configuration import arguments, from_args
from .player import validate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=int, nargs=2, metavar=("X", "Z"))
    parser.add_argument("--from-block", type=int, nargs=2, metavar=("X", "Z"),
                        help="Preview from a different mapped block on this level")
    parser.add_argument("--dimension", default="overworld")
    arguments(parser)
    args = parser.parse_args()
    try:
        config = from_args(args)
        validate(config)
        with (folder() / "sessions.jsonl").open() as log:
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
