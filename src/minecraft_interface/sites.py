"""Named places per world. Home points at one of them and may be unset. Kept with the private state, not in Git."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path


def path():
    return Path.home() / ".local/state/ai_agents/sites.json"


def scope(config):
    return "|".join(str(config[k]) for k in ("host", "port", "version", "world"))


def read():
    try:
        value = json.loads(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return dict(version=1, worlds={})
    if value.get("version") != 1 or not isinstance(value.get("worlds"), dict):
        raise ValueError("Unknown sites file")
    return value


def home(config):
    """Return the home site of this world, or None. Spawn is never used instead."""
    world = read()["worlds"].get(scope(config), {})
    return next((s for s in world.get("sites", ()) if s["id"] == world.get("home")), None)


def settle(config, position, dimension="overworld"):
    """Record a place where the agent stands and make it home. Earlier homes stay known as sites."""
    value = read()
    world = value["worlds"].setdefault(scope(config), dict(sites=[], home=None))
    position = [int(n) for n in position]
    site = next((s for s in world["sites"] if s["position"] == position and s["dimension"] == dimension), None)
    if site is None:
        site = dict(id=f"site-{len(world['sites'])+1}", dimension=dimension, position=position, purpose="home",
                    recorded=datetime.now(timezone.utc).isoformat())
        world["sites"].append(site)
    world["home"] = site["id"]
    write(value)
    return site


def write(value):
    target = path()
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    draft = target.with_suffix(".tmp")
    draft.unlink(missing_ok=True)
    draft.touch(mode=0o600)
    draft.write_text(json.dumps(value, indent=1) + "\n", encoding="utf-8")
    os.replace(draft, target)


def kept(config, kind):
    """What is recorded of one kind in this world, such as marks or plots."""
    return read()["worlds"].get(scope(config), {}).get(kind, [])


def keep(config, kind, entries):
    value = read()
    value["worlds"].setdefault(scope(config), dict(sites=[], home=None))[kind] = entries
    write(value)
