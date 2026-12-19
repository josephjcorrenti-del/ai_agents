"""Compare route reports from the same starting point. Never authorize movement."""
import json
from math import floor


def block(position):
    if not isinstance(position, list) or len(position) != 3:
        return None
    try:
        return tuple(floor(n) for n in position)
    except (TypeError, ValueError, OverflowError):
        return None


def observation(config, events):
    ready = next((e for e in events if e["event"] == "ready"), None)
    if not ready or not ready.get("dimension") or not ready.get("routes"):
        return None
    scope = {key: config[key] for key in ("host", "port", "version", "world", "username")}
    scope.update(dimension=ready["dimension"], position=ready["state"]["position"])
    return {"scope": scope, "routes": ready["routes"]}


def history(path, current):
    if not current or not path.exists():
        return False, None
    scope = current["scope"]
    location = block(scope.get("position"))
    identity = {k: v for k, v in scope.items() if k != "position"}
    seen = False
    previous = None
    with path.open(encoding="utf-8") as log:
        for line in log:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            old = record.get("observation") if isinstance(record, dict) else None
            prior = old.get("scope") if isinstance(old, dict) else None
            if not isinstance(prior, dict) or any(prior.get(k) != v for k, v in identity.items()):
                continue
            if location is not None and block(prior.get("position")) == location:
                seen = True
            if prior == scope:
                if isinstance(old.get("routes"), dict):
                    previous = old["routes"]
    if previous is None:
        return seen, None
    routes = current["routes"]
    return seen, sorted(d for d in previous.keys() | routes.keys() if previous.get(d) != routes.get(d))


def compare(path, current):
    return history(path, current)[1]
