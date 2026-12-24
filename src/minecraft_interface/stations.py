"""Read shared facility observations from the existing session journal."""
import json
from pathlib import Path


def known_tables(lines, config):
    known = {}
    for line in lines:
        try:
            row = json.loads(line)
            scope = row["observation"]["scope"]
            if (not row["passed"] or scope["dimension"] != "overworld" or
                    any(scope[k] != config[k] for k in ("host", "port", "version", "world"))):
                continue
            for item in row["stations"]:
                p = tuple(item["position"])
                if len(p) != 3 or any(type(n) is not int for n in p):
                    continue
                if item["present"] is True:
                    known[p] = dict(position=list(p), site_id=item.get("site_id"),
                                    last_seen=row["timestamp"])
                elif item["present"] is False:
                    known.pop(p, None)
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return list(known.values())


def known_containers(lines, config):
    """Positions of chests seen in this world, oldest first."""
    known = {}
    for line in lines:
        if '"containers"' not in line:
            continue
        try:
            row = json.loads(line)
            scope = row["observation"]["scope"]
            if scope["dimension"] == "overworld" and all(scope[k] == config[k] for k in ("host", "port", "version", "world")):
                known |= {tuple(p): None for p in row["containers"] if len(p) == 3 and all(type(n) is int for n in p)}
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return list(known)


def known_material(item, lines, config, least=3):
    """Places where a scan showed several surface blocks of an item, newest first."""
    found = {}
    for line in lines:
        if '"surfaces"' not in line or f'"{item}"' not in line:
            continue
        try:
            row = json.loads(line)
            scope = row["observation"]["scope"]
            if (row["passed"] and scope["dimension"] == "overworld"
                    and all(scope[k] == config[k] for k in ("host", "port", "version", "world"))
                    and row["resources"]["surfaces"].get(item, 0) >= least):
                center = tuple(row["resources"]["survey"]["center"])
                found.pop(center, None)
                found[center] = None
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return list(found)[::-1]


def nearby_memory(config, read=known_tables):
    path = Path.home() / ".local/state/ai_agents/sessions.jsonl"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as log:
        return read(log, config)
