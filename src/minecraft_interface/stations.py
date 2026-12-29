"""Read shared facility observations from the existing session journal."""
import json
from datetime import datetime

from minecraft_agent_core.hermione import vanished
from ai_agent_core.state import folder as private, follow


def known_tables(lines, config):
    return list(tables(lines, config).values())


def tables(lines, config, known=None):
    known = {} if known is None else known
    for line in lines:
        if '"stations"' not in line:
            continue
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
    return known


def first_seen(lines, config, known=None):
    """When each chest in this world was first seen, by its place, oldest first. Those found gone since are left out.
    With `known` it goes on from there."""
    known = {} if known is None else known
    for line in lines:
        if '"containers"' not in line and '"chest-changed"' not in line and '"unplace"' not in line:
            continue
        try:
            row = json.loads(line)
            if gone := vanished(row, config):
                for p in gone:
                    known.pop(p, None)
                continue
            scope = row["observation"]["scope"]
            if scope["dimension"] == "overworld" and all(scope[k] == config[k] for k in ("host", "port", "version", "world")):
                seen = datetime.fromisoformat(row["timestamp"]) if "timestamp" in row else None
                for p in row["containers"]:
                    if len(p) == 3 and all(type(n) is int for n in p):
                        known.setdefault(tuple(p), seen)
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return known


def known_containers(lines, config):
    """Positions of chests seen in this world and not found gone since, oldest first."""
    return list(first_seen(lines, config))


def nearby_memory(config, read=known_tables):
    path = private() / "sessions.jsonl"
    if not path.exists():
        return []
    # Every one of these can go on from where it was, so only what is new in the journal is read.
    source, finish = {known_tables: (tables, lambda known: [dict(table) for table in known.values()]), known_containers: (first_seen, list)}.get(read, (read, dict))
    who = tuple(config[k] for k in ("host", "port", "version", "world"))
    return finish(follow(path, (source.__name__, *who), dict, lambda known, lines: source(lines, config, known)))
