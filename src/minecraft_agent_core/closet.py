"""The closet: one room for all chests at home, in a fixed order along its walls."""
from math import atan2, ceil, tau

SIDES = ((1, 0), (-1, 0), (0, 1), (0, -1))


def berths(floor, door):
    """Where double chests fit along the walls, once around the room from the door on: each as its two places and the places to stand before them.
    `floor` are the free (x, z) places inside, `door` the place in the wall one comes in by. The corners and the way in stay free,
    and so does a place between any two, or a single chest would join the wrong half."""
    floor, found, used = set(floor), [], set()
    if not floor:
        return []
    middle = sum(x for x, _ in floor)/len(floor), sum(z for _, z in floor)/len(floor)
    walls = {}
    for x, z in floor:
        back = [(dx, dz) for dx, dz in SIDES if (x-dx, z-dz) not in floor]
        if len(back) == 1 and abs(x-door[0])+abs(z-door[1]) > 2:
            walls[x, z] = back[0]  # He opens it from this side.

    def turn(place):
        """How far around the room this is, from the door."""
        return (atan2(place[1]-middle[1], place[0]-middle[0]) - atan2(door[1]-middle[1], door[0]-middle[0])) % tau

    for place in sorted(walls, key=lambda p: (turn(p), p)):
        dx, dz = walls[place]
        for side in sorted(((place[0]+dz, place[1]+dx), (place[0]-dz, place[1]-dx)), key=turn):
            stands = [(x+dx, z+dz) for x, z in (place, side)]
            close = {(x+a, z+b) for x, z in (place, side) for a, b in ((0, 0), *SIDES)}
            if turn(side) > turn(place) and not close & used and walls.get(side) == (dx, dz) and all(s in floor for s in stands):
                used |= {place, side}
                found.append(dict(blocks=(place, side), stands=tuple(stands), facing=(dx, dz)))
                break
    return found


def plan(needs, places, high=3):
    """Which berth is for what, in the order of `needs`: pairs of a sign and how many slots its things fill. Each sign has berths of its own, stacked up
    to `high`, with a little room to grow. Return (sign, berth, level) for each double chest, the lowest level first, and the signs that got too few."""
    wanted = [(sign, max(1, ceil(slots*1.1/54))) for sign, slots in needs]
    # Each gets a berth before any gets a second.
    share = {sign: 1 for sign, _ in wanted[:len(places)]}
    left = len(places)-len(share)
    for sign, count in wanted:
        if sign in share:
            more = min(left, ceil(count/high)-1)
            share[sign], left = 1+more, left-more
    given, spots = [], iter(places)
    for sign, count in wanted:
        own = [next(spots) for _ in range(share.get(sign, 0))]
        given += [(sign, own[n % len(own)], n//len(own)) for n in range(min(count, high*len(own)))]
    return sorted(given, key=lambda entry: entry[2]), [sign for sign, count in wanted if count > high*share.get(sign, 0)]


def grow(plans, words, high=3):
    """Where one more double chest for these things goes: on top of one for the same, or else on the lowest pile. `plans` are the chests so far.
    None when every pile is as high as it may be."""
    piles = {}
    for entry in plans:
        piles.setdefault(frozenset((x, z) for x, _, z in entry["blocks"]), []).append(entry)
    free = [pile for pile in piles.values() if len(pile) < high]
    if not free:
        return None
    top = max(min(free, key=lambda pile: (all(entry["words"] != list(words) for entry in pile), len(pile))), key=lambda entry: entry["blocks"][0][1])
    return dict(top, words=list(words), blocks=[[x, y+1, z] for x, y, z in top["blocks"]], extra=True)


def needs(items, kept, slots):
    """How many slots the things for each sign fill. `kept` gives for each sign, in order, what goes in, and None for all the rest.
    What two signs would take goes to the first one."""
    left, found = {name: n for name, n in items.items() if n}, []
    for sign, names in kept:
        mine = [name for name in left if names is None or name in names]
        found.append((sign, sum(slots(name, left.pop(name)) for name in mine)))
    return found
