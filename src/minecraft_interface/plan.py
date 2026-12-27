"""Preview a level route from a saved survey without contacting Minecraft."""
import argparse
import json

from ai_agent_core.state import folder
from minecraft_agent_core.routes import directions, route
from minecraft_agent_core.survey import valid_survey

from .configuration import arguments, from_args
from .player import validate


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("x", type=int)
    parser.add_argument("z", type=int)
    parser.add_argument("--elevation", action="store_true", help="Preview one-block height changes")
    parser.add_argument("--dimension", default="overworld")
    arguments(parser)
    args = parser.parse_args()
    log = folder() / "sessions.jsonl"
    try:
        config = from_args(args)
        validate(config)
        stamp, sample = latest_survey(log, config, args.dimension)
        print(f"Offline preview for {config['world']} / {args.dimension} from {stamp}")
        print(f"Survey center {sample['center']}, target X/Z ({args.x}, {args.z})")
        path = route(sample, (args.x, args.z), elevation=args.elevation)
        if args.elevation:
            x, y, z = sample["center"]
            print("Candidate waypoints. Headroom requires live checks.")
            for a, b in path[1:]:
                cell = sample["rows"][b-z+5][a-x+5]
                print((a, y + {"+": 1, "-": -1}.get(cell, 0), b))
        print(f"{len(path)-1} steps. {directions(path) or 'Already at target block.'}")
        print("No movement. Live clearance and player footprint remain unchecked.")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Plan unavailable: {exc}\n")


if __name__ == "__main__":
    main()
