"""The keeper of records, without a body. Knows what was in each chest when someone last looked."""
import json
from collections import Counter
from datetime import datetime, timezone
from math import dist


def vanished(row, config):
    """The place of a chest that was not there any more when he went to open it, or None."""
    if row.get("failure") != "chest-changed" or row.get("action") not in ("look", "take", "store", "withdraw"):
        return None  # A furnace is refused with the same word.
    scope = row["observation"]["scope"]
    if scope["dimension"] != "overworld" or any(scope[k] != config[k] for k in ("host", "port", "version", "world")):
        return None
    return tuple(row["plan"]["position"])


def ledger(lines, config):
    """Latest contents of every container opened in this world. The two halves of a double chest are one entry.
    One that was not there any more is forgotten with all that was in it."""
    known = {}
    for line in lines:
        if '"contents"' not in line and '"chest-changed"' not in line:
            continue
        try:
            row = json.loads(line)
            if gone := vanished(row, config):
                # The other half of a double chest may still stand. What is in it has to be looked up again.
                for old in [k for k in known if gone in k]:
                    del known[old]
                continue
            scope = row["observation"]["scope"]
            if (not row["passed"] or scope["dimension"] != "overworld"
                    or any(scope[k] != config[k] for k in ("host", "port", "version", "world"))):
                continue
            found = row["contents"]
            blocks = frozenset(tuple(p) for p in found["blocks"])
            items = {str(name): int(n) for name, n in found["items"].items()}
            for old in [k for k in known if k & blocks]:
                del known[old]
            known[blocks] = dict(items=items, seen=datetime.fromisoformat(row["timestamp"]))
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return known


def stale(chests, known, minutes, now=None):
    """Seen containers whose contents nobody has checked lately."""
    now = now or datetime.now(timezone.utc)
    fresh = {p for blocks, entry in known.items() if (now-entry["seen"]).total_seconds() < 60*minutes for p in blocks}
    return [c for c in chests if tuple(c) not in fresh]


def near(known, place, radius):
    return {blocks: entry for blocks, entry in known.items() if min(dist(p, place) for p in blocks) <= radius}


def stock(known):
    return dict(sum((Counter(entry["items"]) for entry in known.values()), Counter()))
