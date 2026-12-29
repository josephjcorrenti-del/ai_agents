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
            if (not row["passed"] and row.get("action") != "store" or scope["dimension"] != "overworld"
                    or any(scope[k] != config[k] for k in ("host", "port", "version", "world"))):
                continue
            found = row["contents"]
            blocks = frozenset(tuple(p) for p in found["blocks"])
            items = {str(name): int(n) for name, n in found["items"].items()}
            for old in [k for k in known if k & blocks]:
                del known[old]
            known[blocks] = dict(items=items, seen=datetime.fromisoformat(row["timestamp"]), free=found.get("free"))
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return known


def stale(chests, known, minutes, now=None):
    """Seen containers whose contents nobody has checked lately."""
    now = now or datetime.now(timezone.utc)
    fresh = {p for blocks, entry in known.items() if (now-entry["seen"]).total_seconds() < 60*minutes for p in blocks}
    return [c for c in chests if tuple(c) not in fresh]


def near(known, place, radius, also=()):
    """The chests around a place, and those in `also` wherever they stand."""
    return {blocks: entry for blocks, entry in known.items() if min(dist(p, place) for p in blocks) <= radius or not blocks.isdisjoint(also)}


def full(known):
    """Places of the chests that had no free slot when last opened. Where that was not noted, it is worked out from what is in them."""
    def room(blocks, entry):
        free = entry.get("free")
        return 27*len(blocks)-sum(-(-n//64) for n in entry["items"].values()) if free is None else free

    return {p for blocks, entry in known.items() if room(blocks, entry) <= 0 for p in blocks}


PACK = 9  # So many go into one block, and come out of it again.


def loosened(known, packs):
    """The same chests, with every block counted as what comes out of it."""
    back = {block: name for name, block in packs.items()}

    def loose(items):
        total = Counter()
        for name, n in items.items():
            total[back.get(name, name)] += n*(PACK if name in back else 1)
        return dict(total)

    return {blocks: dict(entry, items=loose(entry["items"])) for blocks, entry in known.items()}


def press(held, packs, rules):
    """What to press into blocks next: (item, how many blocks), or None. All that makes whole blocks, from `rules["press"]`
    stacks on. Less than that takes up one slot either way."""
    loads = [(held[name]//PACK, name) for name in packs if held.get(name, 0) >= 64*rules["press"]]
    return max(loads)[::-1] if loads else None


def mixed(known, own):
    """The chests that are not kept for one thing. `own` tells what each of the others is for, by its place."""
    return {blocks: entry for blocks, entry in known.items() if blocks.isdisjoint(own)}


def sort(known, own, rules):
    """What to gather in a chest of its own next: (item, how many lie elsewhere), or None. It is what fills `rules["own"]` stacks,
    the most of it first, or what `rules["first"]` names. What has a chest already goes before that, from one stack on."""
    everywhere, strewn = Counter(stock(known)), Counter(stock(mixed(known, own)))
    loads = [(name in own.values(), name in rules["first"], strewn[name], name) for name, n in everywhere.items() if strewn[name] >= 64 and (n > 64*(rules["own"]-1) or name in own.values())]
    return max(loads)[:1:-1] if loads else None


def stock(known):
    return dict(sum((Counter(entry["items"]) for entry in known.values()), Counter()))
