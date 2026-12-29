"""Places he works from. Home and every outpost have stations and chests in common. An outpost is also supplied from home
and sends home what it does not need. A mining outpost is one of these, dug into the rock beside the way down."""
from collections import Counter

from .hermione import near

WAYS = {"north": (0, -1), "east": (1, 0), "south": (0, 1), "west": (-1, 0)}


class Base:
    """What every base has: a name, stations, and chests with what they held when they were last open."""
    def __init__(self, name, placed=(), chests=()):
        self.name, self.placed, self.chests = name, list(placed), list(chests)

    def spots(self, item):
        return [at for name, at in self.placed if name == item]

    def lacking(self, stations):
        """The furniture that is not standing yet, by name."""
        return {name: n-len(self.spots(name)) for name, n in stations.items() if n > len(self.spots(name))}

    def lose(self, at):
        """A station that is not there any more."""
        self.placed = [p for p in self.placed if p[1] != at]
        self.chests = [c for c in self.chests if at not in c[0]]

    def note(self, contents):
        """What a chest here holds, as seen just now."""
        blocks = tuple(tuple(p) for p in contents["blocks"])
        self.chests = [c for c in self.chests if not set(blocks) & set(c[0])] + [(blocks, dict(contents["items"]))]

    def held(self):
        """Everything in the chests here when they were last open."""
        return sum((Counter(items) for _, items in self.chests), Counter())


class Home(Base):
    """Where he comes back to. Its chests are all those near it that anyone has opened."""
    def __init__(self, position, ledger, radius, also=()):
        super().__init__("home", chests=[(tuple(sorted(blocks)), entry["items"]) for blocks, entry in near(ledger, position, radius, also).items()])
        self.position = tuple(position)


class Outpost(Base):
    """What every outpost has beside that: a place chosen for it, which is dug or built, furnished and lit."""
    def __init__(self, name, start, direction, dug=False, lit=False, placed=(), chests=()):
        super().__init__(name, placed, chests)
        self.start, self.direction, self.dug, self.lit = tuple(start), direction, dug, lit

    def lots(self):
        """Where things go: `dig`, `put` as (item, stand, place), `torch` and the `post` to stand at. Each kind has its own."""
        raise NotImplementedError

    def ready(self):
        return self.dug and len(self.placed) == len(self.lots()["put"])

    def record(self):
        return dict(start=self.start, direction=self.direction, dug=self.dug, lit=self.lit, placed=self.placed, chests=self.chests)

    @classmethod
    def restore(cls, name, value):
        """From what `record` gave. Raises when it makes no sense."""
        base = cls(name, value["start"], str(value["direction"]), bool(value["dug"]), bool(value["lit"]),
                   [(str(item), tuple(at)) for item, at in value["placed"]],
                   [(tuple(tuple(p) for p in blocks), {str(n): int(c) for n, c in items.items()}) for blocks, items in value["chests"]])
        base.lots()
        return base


class MiningRoom(Outpost):
    """A passage of two blocks beside the stairs of a mine, then three by three.
    Chests and furnace stand along the far wall, the table beside the way in."""
    def lots(self):
        (x, y, z), (dx, dz) = self.start, WAYS[self.direction]

        def at(i, j):
            return x+dx*i-dz*j, y, z+dz*i+dx*j

        dig = [(1, 0), (2, 0), (3, 0), (3, 1), (4, 1), (5, 1), (5, 0), (5, -1), (4, -1), (3, -1), (3, 0), (4, 0)]
        put = [("chest", (4, -1), (5, -1)), ("chest", (4, 0), (5, 0)), ("furnace", (4, 1), (5, 1)), ("crafting_table", (3, 0), (3, 1))]
        return dict(dig=[at(*c) for c in dig], put=[(item, at(*s), at(*p)) for item, s, p in put], torch=at(3, -1), post=at(4, 0))

    @staticmethod
    def ground(place, direction):
        """All the blocks that must be untouched for a room here."""
        (x, y, z), (dx, dz) = place, WAYS[direction]
        return [(x+dx*a-dz*b, y+h, z+dz*a+dx*b) for a in range(1, 7) for b in range(-2, 3) for h in range(-2, 3)]


def owned(bases, carried=()):
    """All there is, wherever it lies."""
    return sum((base.held() for base in bases), Counter(carried))


def family(name, knowledge):
    return knowledge.tree_logs if name == "$log" else [name]


def supplies(goals, home, outpost, carried, knowledge):
    """What to bring to an outpost: of each of these the agreed share of all we have, a stack at most, less what is there or on him."""
    rules, wanted = knowledge.policy["outpost"], {}
    for goal in goals:
        names = family(goal, knowledge)
        here, at_home = sum(outpost.get(n, 0)+carried.get(n, 0) for n in names), sum(home.get(n, 0) for n in names)
        lack = min(rules["stack"], (here+at_home)//rules["share"]) - here
        for name in sorted(names, key=lambda n: (-home.get(n, 0), n)):
            if (n := min(lack, home.get(name, 0))) > 0:
                wanted[name] = n
                lack -= n
    return wanted


def allowance(goal, home, outpost, carried, knowledge):
    """How much of this an outpost keeps when he leaves: the agreed share of all we have, a stack at most. The rest goes home."""
    rules = knowledge.policy["outpost"]
    return min(rules["stack"], (home.get(goal, 0)+outpost.get(goal, 0)+carried.get(goal, 0))//rules["share"])
