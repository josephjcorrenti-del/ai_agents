"""Work on the fields near home: what to do next and where to stand for it. The adapter cuts and plants."""
from math import dist, hypot

from .atlas import WALKABLE

BESIDE = 1  # What falls this many blocks around him is picked up without another step.
NEIGHBOR = 3  # A plant this close decides what is planted beside it.
LOST = 4  # Places in a row he could not get to before he gives up on a field.
STOP = 4  # What one stop costs him, in blocks of walking.
BATCH = 32  # Places the adapter takes in one go.


class Farming:
    """An order to work on one crop or on all of them. Keeps count across danger and nights."""
    def __init__(self, crops, every=False):
        self.crops = list(crops)  # Still to be worked on.
        self.every = every  # The whole farm, so what does not grow here is passed over.
        self.found = self.toured = False  # Whether there was any field at all, and whether he went around home to look.
        self.cut = self.planted = 0  # For the crop he is working on.
        self.told = False
        self.entry, self.finished, self.trouble = None, False, ""


def places(field, seeds, tried=()):
    """What there is to do in a field: cut what is ripe, and plant what is bare while there are seeds."""
    todo = [tuple(p) for p in field["ripe"]] + ([tuple(p) for p in field["bare"]] if seeds else [])
    return [p for p in todo if p not in tried]


def claim(view, item, crops):
    """The part of what is in sight that belongs to one crop. A bare place belongs to the plant next to it, else to anyone."""
    plants = [(tuple(p), name) for name, field in view["fields"].items() if crops[name].get("soil") == crops[item].get("soil")
              for p in field["ripe"]+field["growing"]]

    def ours(place):
        far, owner = min(((dist(p, place), name != item, name) for p, name in plants), default=(NEIGHBOR+1, False, item))[::2]
        return far > NEIGHBOR or owner == item

    bare = view.get("bare", {}).get(crops[item].get("soil"), [])
    return dict(view["fields"].get(item, dict(ripe=[], growing=[])), bare=[p for p in bare if ours(p)])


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
