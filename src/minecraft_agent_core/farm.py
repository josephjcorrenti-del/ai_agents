"""Work on the fields near home: what to do next and where to stand for it. The adapter cuts and plants."""
from math import dist, hypot

from .atlas import WALKABLE

BESIDE = 1  # What falls this many blocks around him is picked up without another step.
NEIGHBOR = 3  # A plant this close decides what is planted beside it.
PLOT = 2  # Blocks from the middle of a field he laid out to its edge.
WATERED = 4  # So far one block of water keeps farmland wet.
STOP = 4  # What one stop costs him, in blocks of walking.
BATCH = 32  # Places the adapter takes in one go.


class Farming:
    """An order to work on one crop or on all of them. Keeps count across danger and nights."""
    def __init__(self, crops, every=False):
        self.crops = list(crops)  # Still to be worked on.
        self.new = False  # Asked for a field of its own.
        self.every = every  # The whole farm, so what does not grow here is passed over.
        self.found = self.toured = False  # Whether there was any field at all, and whether he went around home to look.
        self.cut = self.planted = 0  # For the crop he is working on.
        self.told = False
        self.entry, self.finished, self.trouble = None, False, ""


class Planting:
    """An order to look after the tree farm: cut what is grown and plant. Or to cut only, for the wood. Keeps count across danger and nights."""
    def __init__(self, fell=False, most=None, kind=None):
        self.kind = kind  # The only sapling to plant, or None for any.
        self.fell, self.felled = fell, 0  # Asked for the harvest, so he goes around all of it, home included.
        self.most = most  # So many trees are wanted for their wood, as a part of another order.
        self.full = False  # No more trees fit in.
        self.planted, self.growing = 0, set()
        self.told = self.finished = False
        self.entry, self.trouble = None, ""


def places(field, seeds, tried=()):
    """What there is to do in a field: cut what is ripe, and plant what is bare while there are seeds."""
    todo = [tuple(p) for p in field["ripe"]] + ([tuple(p) for p in field["bare"]] if seeds else [])
    return [p for p in todo if p not in tried]


def within(place, plot, reach=PLOT):
    """Whether a place belongs to a field he laid out."""
    x, y, z = plot["center"]
    return max(abs(place[0]-x), abs(place[2]-z)) <= reach and abs(place[1]-y) <= 1


def square(plot):
    """The places for plants in such a field, from the middle outwards. The middle holds the water."""
    x, y, z = plot["center"]
    spots = [(x+a, y, z+b) for a in range(-PLOT, PLOT+1) for b in range(-PLOT, PLOT+1) if a or b]
    return sorted(spots, key=lambda p: (dist(p, (x, y, z)), p))


def claim(view, item, crops, plots=(), farms=(), own=0):
    """The part of what is in sight that belongs to one crop. A bare place belongs to the plant next to it, else to anyone.
    In a field that was laid out for one crop nothing else is planted, nor on open ground up to `own` blocks from a farm that is named for others:
    `farms` holds where such farms are and their crops. The places for stems in a pumpkin patch are for nothing else."""
    patches = {tuple(p): name for name, spots in view.get("patches", {}).items() for p in spots}
    plants = standing(view, item, crops)

    def beside(place):
        """The crop of the nearest plant, or None when there is none close by."""
        return min(((dist(p, place), name) for p, name in plants), default=(NEIGHBOR+1, None))

    def ours(place):
        if crop := keeper(place, plots, plants):
            return crop == item
        if tuple(place) in patches:
            return patches[tuple(place)] == item
        far, owner = min(((dist(p, place), name != item, name) for p, name in plants), default=(NEIGHBOR+1, False, item))[::2]
        if far <= NEIGHBOR:
            return owner == item
        named = min(((dist(at, place), grows) for at, grows in farms if grows and dist(at, place) <= own), default=None)
        return named is None or item in named[1]

    bare = view.get("bare", {}).get(crops[item].get("soil"), [])
    found = dict(view["fields"].get(item, dict(ripe=[], growing=[])), bare=[p for p in bare if ours(p)])
    # What was trampled in the field of this crop. Nobody else's ground is touched, nor any without a plant near it.
    worn = [p for p in view.get("trampled", ()) if crops[item].get("soil") == "farmland" and ours(p) and (tuple(p) in patches or beside(p)[0] <= NEIGHBOR and beside(p)[1] == item)]
    return found | (dict(trampled=worn) if worn else {})


def keeper(place, plots, plants):
    """The crop a place belongs to because of a field laid out for it, or None. Such a field may have grown as far as its water reaches.
    There a place counts as part of it while most of what grows around is that crop. `plants` are places and their crops."""
    for plot in plots:
        if within(place, plot):
            return plot["crop"]
    for plot in plots:
        if within(place, plot, WATERED):
            grown = [name for p, name in plants if within(p, plot, WATERED)]
            if grown.count(plot["crop"]) > len(grown)/2:
                return plot["crop"]
    return None


def standing(view, item, crops):
    """What grows on the same kind of ground as this crop, as places and crops."""
    return [(tuple(p), name) for name, field in view["fields"].items() if crops[name].get("soil") == crops[item].get("soil")
            for p in field["ripe"]+field["growing"]]


def strays(targets, item, plots, plants):
    """Those of these places that belong to a field laid out for another crop."""
    return [p for p in targets if keeper(p, plots, plants) not in (None, item)]


def near(field, home, reach):
    """Leave out plants too far from home, which may be anyone's."""
    return {kind: [p for p in spots if dist(p, home) <= reach] for kind, spots in field.items()}


def circuit(home, size, here):
    """Eight places around home, once around from the nearest one."""
    if not size:
        return []
    x, _, z = home
    ring = [(x+a*size, z+b*size) for a, b in ((0, -1), (.7, -.7), (1, 0), (.7, .7), (0, 1), (-.7, .7), (-1, 0), (-.7, -.7))]
    ring = [(round(a), round(b)) for a, b in ring]
    first = min(range(8), key=lambda n: hypot(ring[n][0]-here[0], ring[n][1]-here[2]))
    return ring[first:] + ring[:first]


def stand(todo, atlas, here, refused=()):
    """The place that takes the least walking for what he reaches from it, with what he can do there. None when there is no such place."""
    options = {}
    for x, y, z in todo:
        for dx in range(-BESIDE, BESIDE+1):
            for dz in range(-BESIDE, BESIDE+1):
                cell = x+dx, z+dz
                ground = atlas.at(cell)
                # Not on top of the fruit he is about to cut.
                if ground and ground[1] in WALKABLE and abs(ground[0]-y) <= 1 and (cell[0], ground[0]-1, cell[1]) not in todo and (cell[0], ground[0], cell[1]) not in refused:
                    options.setdefault((cell[0], ground[0], cell[1]), []).append((x, y, z))
    if not options:
        return None
    place = min(options, key=lambda p: ((dist(p, here)+STOP)/len(options[p]), p))
    return place, options[place][:BATCH]


def meadow(atlas, here, reach, visited=(), least=4):
    """The nearest place on the map where several plants grow wild, away from those already visited. None when there is none."""
    best = None
    for record in atlas.every():
        if record["step"] != 1 or record["kinds"].count("p") < least:
            continue
        x, z = record["chunk"][0]*16, record["chunk"][1]*16
        for i, (height, kind) in enumerate(zip(record["heights"], record["kinds"])):
            place = x+i % 16, height, z+i//16
            if kind == "p" and (far := dist(place, here)) <= reach and (best is None or far < best[0]) and all(dist(place, v) > 12 for v in visited):
                best = far, place
    return best and best[1]


def batches(items, most=64):
    """Split a load into parts that one visit to a chest can move."""
    left, parts = dict(items), []
    while left:
        part, room = {}, most
        for name in list(left):
            n = min(left[name], room)
            if n:
                part[name], room, left[name] = n, room-n, left[name]-n
            if not left[name]:
                del left[name]
        parts.append(part)
    return parts
