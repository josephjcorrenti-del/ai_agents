"""Search pattern around a place: out, sideways, and back on the diagonal. Then the next direction, then further out."""
from math import hypot
from minecraft_interface.player import DIRECTIONS


def triangles(rules):
    """Size, direction and turn of every triangle, nearest ring first. The local rings come before the long ones."""
    sizes = [*rules["local"], *(ring*rules["step"] for ring in range(1, rules["rings"]+1))]
    return [(size, direction, turn) for size in sizes
            for turn in rules["turns"] for direction in rules["directions"]]


def waypoints(origin, size, direction, turn, hop):
    """Points to pass, at most `hop` apart. The last side ends just before the origin."""
    x, z = origin
    dx, dz = DIRECTIONS[direction]
    sx, sz = (dz, -dx) if turn == "left" else (-dz, dx)
    corners = [(x, z), (x+dx*size, z+dz*size), (x+(dx+sx)*size, z+(dz+sz)*size), (x, z)]
    points = []
    for (ax, az), (bx, bz) in zip(corners, corners[1:]):
        parts = max(1, -int(-hypot(bx-ax, bz-az)//hop))
        points += [(round(ax+(bx-ax)*i/parts), round(az+(bz-az)*i/parts)) for i in range(1, parts+1)]
    return points[:-1]


def homeward(crumbs, here, home, reach):
    """The remembered place that gets him furthest towards home without a long walk."""
    left = hypot(here[0]-home[0], here[2]-home[2])
    near = [c for c in crumbs if hypot(c[0]-here[0], c[2]-here[2]) <= reach
            and hypot(c[0]-home[0], c[2]-home[2]) < left-4]
    return min(near, key=lambda c: hypot(c[0]-home[0], c[2]-home[2]), default=None)
