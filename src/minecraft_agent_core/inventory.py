"""Inventory snapshots contain counts only. Never infer a full inventory from a delta."""
from collections import Counter
import json
from minecraft_knowledge.names import valid


def totals(items):
    if not isinstance(items, list):
        raise ValueError("Missing inventory")
    counts = Counter()
    for stack in items:
        if not isinstance(stack, dict):
            raise ValueError("Invalid stack")
        name, amount = stack.get("name"), stack.get("count")
        if not valid(name) or type(amount) is not int or amount < 1:
            raise ValueError("Invalid item or count")
        counts[name] += amount
    return dict(sorted(counts.items()))


def latest(log, config, dimension):
    expected = {key: config[key] for key in ("host", "port", "world", "version", "username")}
    expected["dimension"] = dimension
    found = None
    for line in log:
        try:
            record = json.loads(line)
            scope = record["observation"]["scope"]
            if any(scope[k] != value for k, value in expected.items()):
                continue
            if record.get("failure") == "death":
                found = None
                continue
            if record["action"] == "harvest":
                found = None
            if record["passed"] is True and "inventory" in record:
                found = record["timestamp"], totals(record["inventory"])
        except (KeyError, TypeError, ValueError):
            continue
    if found is None:
        raise ValueError("No complete inventory. Run python -m minecraft_interface.player inspect first.")
    return found
