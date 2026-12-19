"""Compare route reports from the same starting point. Never authorize movement."""
import json


def observation(config, events):
    ready = next((e for e in events if e["event"] == "ready"), None)
    if not ready or not ready.get("dimension") or not ready.get("routes"):
        return None
    scope = {key: config[key] for key in ("host", "port", "version", "world", "username")}
    scope.update(dimension=ready["dimension"], position=ready["state"]["position"])
    return {"scope": scope, "routes": ready["routes"]}


def compare(path, current):
    if not current or not path.exists():
        return None
    previous = None
    with path.open(encoding="utf-8") as log:
        for line in log:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            old = record.get("observation") if isinstance(record, dict) else None
            if isinstance(old, dict) and old.get("scope") == current["scope"]:
                if isinstance(old.get("routes"), dict):
                    previous = old["routes"]
    if previous is None:
        return None
    routes = current["routes"]
    return sorted(d for d in previous.keys() | routes.keys() if previous.get(d) != routes.get(d))
