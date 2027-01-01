"""The keeper of records, without a body. Knows what was in each chest when someone last looked."""
import json
import textwrap
from collections import Counter
from datetime import datetime, timezone
from fnmatch import fnmatch
from math import ceil, dist


def vanished(row, config):
    """The places of chests that he took away, or that were not there any more when he went to open them."""
    if row.get("action") == "unplace" and row.get("passed"):
        gone = row["removed"]
    elif row.get("failure") == "chest-changed" and row.get("action") in ("look", "take", "store", "withdraw", "unplace"):
        gone = [row["plan"]["position"]]
    else:
        return set()  # A furnace is refused with the same word.
    scope = row["observation"]["scope"]
    if scope["dimension"] != "overworld" or any(scope[k] != config[k] for k in ("host", "port", "version", "world")):
        return set()
    return {tuple(p) for p in gone}


def ledger(lines, config, known=None):
    """Latest contents of every container opened in this world. The two halves of a double chest are one entry.
    One that was not there any more is forgotten with all that was in it. With `known` it goes on from there."""
    known = {} if known is None else known
    for line in lines:
        if '"contents"' not in line and '"chest-changed"' not in line and '"unplace"' not in line:
            continue
        try:
            row = json.loads(line)
            if gone := vanished(row, config):
                # The other half of a double chest may still stand. What is in it has to be looked up again.
                for old in [k for k in known if gone & k]:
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


def losses(lines, config, known=None):
    """Chests that were gone when someone came to open them, those that were put up and those that were taken away, each with the time.
    With `known` it goes on from there."""
    known = {} if known is None else known
    gone, made, moved = (known.setdefault(key, {}) for key in ("gone", "made", "moved"))
    for line in lines:
        if '"containers"' not in line and '"chest-changed"' not in line and '"unplace"' not in line:
            continue
        try:
            row = json.loads(line)
            at = datetime.fromisoformat(row["timestamp"])
            if away := vanished(row, config):
                for p in away:
                    if made.pop(p, None):
                        (moved if row["action"] == "unplace" and row.get("passed") else gone)[p] = at
                continue
            scope = row["observation"]["scope"]
            if scope["dimension"] == "overworld" and all(scope[k] == config[k] for k in ("host", "port", "version", "world")):
                for p in row["containers"]:
                    if len(p) == 3 and all(type(n) is int for n in p) and tuple(p) not in made:
                        made[tuple(p)] = at
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return known


def to_replace(known, home, radius, days, now=None, settle=60):
    """How many of the chests lost at home lately nobody has put up again. The halves of a double chest count one each.
    A chest that was picked up and stands elsewhere within `settle` minutes was only moved. Empty ones that were tidied away are not missed."""
    now, missing, picked = now or datetime.now(timezone.utc), 0, []
    events = sorted((at, key) for key in ("gone", "made", "moved") for p, at in known.get(key, {}).items() if dist(p, home) <= radius)
    for at, key in events:
        if key == "gone":
            missing += (now-at).total_seconds() < 86400*days
        elif key == "moved":
            picked.append(at)
        else:
            picked = [then for then in picked if (at-then).total_seconds() < 60*settle]
            if picked:
                picked.pop(0)
            else:
                missing = max(0, missing-1)
    return missing


def stale(chests, known, minutes, now=None):
    """Seen containers whose contents nobody has checked lately."""
    now = now or datetime.now(timezone.utc)
    fresh = {p for blocks, entry in known.items() if (now-entry["seen"]).total_seconds() < 60*minutes for p in blocks}
    return [c for c in chests if tuple(c) not in fresh]


def near(known, place, radius, also=()):
    """The chests around a place, and those in `also` wherever they stand."""
    return {blocks: entry for blocks, entry in known.items() if min(dist(p, place) for p in blocks) <= radius or not blocks.isdisjoint(also)}


def room(blocks, entry):
    """How many slots of a chest were free when it was last opened. Where that was not noted, it is worked out from what is in it."""
    free = entry.get("free")
    return 27*len(blocks)-sum(-(-n//64) for n in entry["items"].values()) if free is None else free


def full(known):
    """Places of the chests that had no free slot when last opened."""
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
    stacks on. Less than that takes up one slot either way. Of what is in `rules["loose"]` so many stay as they are, for tools and armour."""
    spare = {name: held.get(name, 0)-rules["loose"].get(name, 0) for name in packs}
    loads = [(n//PACK, name) for name, n in spare.items() if n >= 64*rules["press"]]
    return max(loads)[::-1] if loads else None


def mixed(known, own):
    """The chests that are not kept for one thing. `own` tells what each of the others is for, by its place."""
    return {blocks: entry for blocks, entry in known.items() if blocks.isdisjoint(own)}


class Kept(frozenset):
    """The items a chest is kept for. The lower the `tier`, the earlier a thing goes there: 0 what the owner names on a sign,
    1 what the keeper planned, 2 signs for whole kinds, such as blocks."""
    tier = 0


def rank(kept):
    """Which chest a thing goes to first. After the tier it is the one for the fewest kinds of things."""
    return getattr(kept, "tier", 0), len(kept)


def broad(words, groups):
    """Whether these stand for a whole kind of items, such as food."""
    return any(pattern[0] == "#" for word in words for pattern in groups.get(word, ()))


def members(words, groups, mechanics):
    """All items that belong in a chest kept for these: names of items, which count with the blocks they are pressed into, or of groups."""
    kinds, found = mechanics["kinds"], set()
    for word in words:
        if word not in groups:
            found |= {word, mechanics["packs"].get(word, word)}
        for pattern in groups.get(word, ()):
            found |= set(kinds[pattern[1:]]) if pattern[0] == "#" else {n for names in kinds.values() for n in names if fnmatch(n, pattern)}
    return frozenset(found)


def slots(name, n, mechanics):
    """How many places in a bag or a chest so many of a thing take up."""
    return ceil(n/next((int(size) for size, names in mechanics["stacks"].items() if name in names), 64))


def cut(items, room, mechanics):
    """As much of these items as fits into so many places."""
    load = {}
    for name, n in items.items():
        size = 64//slots(name, 64, mechanics)
        if room > 0 and n > 0:
            load[name] = min(n, room*size)
            room -= slots(name, load[name], mechanics)
    return load


def tightest(name, own, packed=()):
    """The rank of the chest with room where this thing goes first. None when there is no such chest.
    `own` tells which items each kept chest is for, by its place. `packed` are the full ones."""
    return min((rank(kept) for at, kept in own.items() if name in kept and at not in packed), default=None)


def sort(known, own, rules, names=None):
    """What to put up a new chest for: (item, how many lie about), or None. It is what fills `rules["own"]` stacks and has no chest with room yet,
    the most of it first, or what `rules["first"]` names. For one of `names` a single stack is enough."""
    everywhere, strewn, packed = Counter(stock(known)), Counter(stock(mixed(known, own))), full(known)
    loads = [(name in rules["first"], strewn[name], name) for name, n in everywhere.items()
             if strewn[name] >= 64 and (n > 64*(rules["own"]-1) if names is None else name in names) and tightest(name, own, packed) is None]
    return max(loads)[:0:-1] if loads else None


def due(known, own, names=None):
    """What lies in chests for everything and has a chest of its own with room: how many by name."""
    packed = full(known)
    return {name: n for name, n in stock(mixed(known, own)).items() if n > 0 and (names is None or name in names) and tightest(name, own, packed) is not None}


def strays(known, own, names=None):
    """What lies in a chest that is kept for something else, or belongs first into another one with room: [(places of the chest, its items by name)]."""
    packed, found = full(known), []
    for blocks, entry in known.items():
        kept = next((own[p] for p in blocks if p in own), None)
        if kept is None:
            continue
        others = {name: n for name, n in entry["items"].items() if n > 0 and (names is None or name in names) and
                  (name not in kept or (tightest(name, own, packed) or rank(kept)) < rank(kept))}
        if others:
            found.append((blocks, others))
    return found


def unboxed(known, own, inbox, leave=()):
    """What lies in chests without a sign or a plan while the one for unsorted things has room:
    [(places of the chest, its items by name)] and how many slots are free. `leave` are chests to keep out of it."""
    free = sum(max(0, room(blocks, entry)) for blocks, entry in known.items() if not blocks.isdisjoint(inbox))
    found = [(blocks, dict(entry["items"])) for blocks, entry in known.items() if any(entry["items"].values()) and blocks.isdisjoint({*own, *inbox, *leave})]
    return (found, free) if free else ([], 0)


def idle(known, own, leave, since, minutes, reserve=1, now=None, piled=False):
    """Empty chests nobody needs: no sign, no plan, not in a pile, and known for some minutes, so that the owner has time to put up a sign.
    For loose things `reserve` free slots stay, in the largest of them if need be. `own` are the chests kept for something, `since` tells when each was first seen.
    With `piled` a pile is taken down too, from the top."""
    now, every = now or datetime.now(timezone.utc), {p for blocks in known for p in blocks}
    found = [blocks for blocks, entry in known.items() if not any(entry["items"].values()) and blocks.isdisjoint({*own, *leave})
             and not any((x, y+up, z) in every for x, y, z in blocks for up in ((1,) if piled else (-1, 1)))
             and all(since.get(p) and (now-since[p]).total_seconds() >= 60*minutes for p in blocks)]
    left = sum(max(0, room(blocks, entry)) for blocks, entry in known.items() if blocks not in found and blocks.isdisjoint(own))
    return found if left >= reserve else sorted(found, key=len, reverse=True)[1:]


def crowded(signs, known):
    """Signs whose chests are all full: [(what they are for, the places of one such chest)]. What nobody has looked into counts as having room."""
    packed, groups = full(known), {}
    for sign in signs:
        if sign["kind"] in ("item", "unsorted"):
            groups.setdefault(tuple(sign.get("of") or [sign["kind"]]), []).append([tuple(p) for p in sign["blocks"]])
    return [(words, chests[-1]) for words, chests in groups.items() if all(any(p in packed for p in blocks) for blocks in chests)]


def lettering(words, width=15, lines=4):
    """What to write on a sign for these items or groups, line by line. None when it does not fit."""
    text = textwrap.wrap(" and ".join(word.replace("_", " ") for word in words).capitalize(), width, break_long_words=False)
    return "\n".join(text) if text and len(text) <= lines and all(len(line) <= width for line in text) else None


def spent(stores, known, own, signed):
    """The places of planned chests that are not needed for their item any more: the owner has put a sign there,
    or it is empty and the item goes to a better one with room. `stores` are the plans, `own` as above."""
    packed, bare = full(known), {p for blocks, entry in known.items() if not any(entry["items"].values()) for p in blocks}
    return {at for at, item in stores.items() if at in signed or at in bare and at in own and (tightest(item, own, packed) or rank(own[at])) < rank(own[at])}


def reread(signs, labels, here, reach=12, rise=3):
    """The signs at chests as they are after a look around from `here`. A chest seen without one, or gone, has none any more."""
    seen = {tuple(p) for label in labels for p in label["blocks"]}

    def around(p):
        return max(abs(p[0]-here[0]), abs(p[2]-here[2])) <= reach and abs(p[1]-here[1]) <= rise

    old = [sign for sign in signs if not any(tuple(p) in seen or around(p) for p in sign["blocks"])]
    return old + [{key: label[key] for key in ("blocks", "kind", "of") if key in label} for label in labels if label["kind"]]


def stock(known):
    return dict(sum((Counter(entry["items"]) for entry in known.values()), Counter()))


GRADES = ("wooden", "stone", "iron", "diamond", "netherite")


def tier(held, levels):
    """The level of somebody's equipment. `levels` maps each, the lowest first, to the pieces it takes. Each level takes those below, and better pieces count."""
    grades = {}
    for name in held:
        grade, _, piece = name.partition("_")
        if grade in GRADES:
            grades[piece] = max(grades.get(piece, 0), GRADES.index(grade))
    reached = next(iter(levels))
    for level, pieces in levels.items():
        if any(grades.get(piece, -1) < GRADES.index(grade) for grade, _, piece in (name.partition("_") for name in pieces)):
            break
        reached = level
    return reached
