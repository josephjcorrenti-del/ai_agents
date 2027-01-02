"""Work out how to get something nobody has a recipe for, from single skills: what each one needs, and what it brings about.

No way is written down anywhere. From the wish he goes back over whatever brings it about to what he has and knows, and takes the
way that costs least: how far it is, how much work and how dangerous. After every deed he works it out anew, so a way that is closed
or a lucky find changes the plan."""
from collections import Counter
from dataclasses import dataclass, replace
from math import dist

from . import discovery

DEEP = 12  # So many links a chain may have.


@dataclass(frozen=True)
class Deed:
    """One thing to do: a skill, or `make` for all he does with recipes, `dig` for ore in the mine and `fetch` for what lies in another world."""
    skill: str
    what: str
    n: int = 1
    at: tuple | None = None


@dataclass(frozen=True)
class Now:
    """How things stand at one point of a plan."""
    stock: Counter
    position: tuple
    places: dict             # What he knows a place for: name to ((position, how much there is), ...).
    where: str = "overworld"
    cost: float = 0
    deeds: tuple = ()
    takes: tuple = ()        # What of his things each deed needs: a tuple of (item, n) for every deed.

    def do(self, deed, cost, takes=()):
        far = dist(self.position, deed.at) if deed.at else 0
        return replace(self, cost=self.cost+cost+far, position=deed.at or self.position, deeds=(*self.deeds, deed), takes=(*self.takes, tuple(takes)))


class Means:
    """`barred` are the deeds that did not work, as (skill, place or None). `digs` tells which ores he can go and dig for."""
    def __init__(self, knowledge, home, barred=(), digs=lambda item: False):
        self.knowledge, self.home, self.barred, self.digs = knowledge, home, set(barred), digs
        self.skills, self.rules = knowledge.mechanics["skills"], knowledge.policy["means"]

    def plan(self, item, n, stock, position, places):
        """The cheapest way to this many of an item, as the state at its end, or None when he sees none."""
        now = Now(Counter(stock), tuple(position), {k: tuple(v) for k, v in places.items()})
        return self.have(item, n, now, ())

    def price(self, skill, n=1):
        return self.rules["effort"][skill]*n + self.rules["risk"].get(skill, 0)

    @staticmethod
    def best(options):
        return min((o for o in options if o), key=lambda o: (o.cost, len(o.deeds)), default=None)

    def have(self, item, n, now, trail):
        """See to it that this many are in stock."""
        short = n-now.stock[item]
        if short <= 0:
            return now
        if ("item", item) in trail or len(trail) >= DEEP:
            return None
        trail = (*trail, ("item", item))
        options = [self.make(item, n, now, trail)]
        if self.digs(item) and ("dig", None) not in self.barred:
            options.append(self.gain(now.do(Deed("dig", item, short, self.home), self.price("dig")), item, short))
        for name, skill in self.skills.items():
            if skill["gives"] == "item:"+item:
                options.append(self.use(name, skill, item, n, now, trail))
        place = self.knowledge.mechanics["origins"].get(item)
        if any(skill["gives"] == "in:"+str(place) for skill in self.skills.values()) and ("fetch", None) not in self.barred:
            if there := self.be(place, now, trail):
                options.append(self.gain(there.do(Deed("fetch", item, short), self.price("fetch")), item, short))
        return self.best(options)

    @staticmethod
    def gain(now, item, n):
        return replace(now, stock=now.stock+Counter({item: n}))

    def make(self, item, n, now, trail):
        """With a recipe, when everything it takes is there or can be got."""
        lacks = discovery.missing(item, n, {}, now.stock, self.knowledge)
        if lacks is None or item in lacks or ("make", None) in self.barred:
            return None
        before = now
        for name, count in sorted(lacks.items()):
            # What the other parts take is not there for this one.
            now = self.have(name, before.stock[name]+count, now, trail)
            if now is None:
                return None
        deed = Deed("make", item, n-before.stock[item], self.home)
        parts = self.knowledge.recipes.get(item, {}).get("inputs", ())
        spent = Counter({p["item"]: p["count"]*deed.n for p in parts if not p["item"].startswith("$")})
        return self.gain(replace(now, stock=now.stock-spent).do(deed, self.price("make")), item, deed.n)

    def use(self, name, skill, item, n, now, trail):
        """With a skill, at one place after the other until there is enough."""
        short = n-now.stock[item]
        known = next((need.split(":")[1] for need in skill["needs"] if need.startswith("known:")), None)
        if known is None:
            ready = self.meet(name, skill, None, now, trail)
            return ready and self.gain(ready[0].do(Deed(name, item, short), self.price(name, short), ready[1]), item, short)
        options = []
        # Tools first, and then out to the place.
        if not (ready := self.meet(name, skill, known, now, trail)):
            return None
        for there, place, amount in self.know(known, ready[0], trail):
            if (name, place) in self.barred:
                continue
            got = min(short, amount)
            after = self.gain(there.do(Deed(name, item, got, place), self.price(name, got), ready[1]), item, got)
            # Here is no more than this, so the rest has to come from somewhere else.
            left = {k: tuple(p for p in v if k != known or p[0] != place) for k, v in after.places.items()}
            options.append(after if got == short else self.have(item, n, replace(after, places=left), trail[:-1]) if len(now.deeds) < DEEP else None)
        return self.best(options)

    def meet(self, name, skill, known, now, trail):
        """See to all a skill needs beside the place. Return how things stand then and what of it he has to have on him."""
        takes = []
        for need, count in skill["needs"].items():
            kind, what = need.split(":")
            if kind == "known" and what == known:
                continue
            now = self.have(what, count, now, trail) if kind in ("item", "tool") else self.be(what, now, trail) if kind == "in" else None
            if now is None:
                return None
            if kind in ("item", "tool"):
                takes.append((what, count))
            if kind == "item":
                now = replace(now, stock=now.stock-Counter({what: count}))
        return now, takes

    def know(self, what, now, trail):
        """Every way to a place of this kind, as (how things stand then, the place, how much there is)."""
        for place, amount in now.places.get(what, ())[:self.rules["choices"]]:
            yield now, place, amount
        if ("known", what) in trail or len(trail) >= DEEP:
            return
        trail = (*trail, ("known", what))
        for name, skill in self.skills.items():
            if skill["gives"] != "known:"+what:
                continue
            base = next((need.split(":")[1] for need in skill["needs"] if need.startswith("known:")), None)
            if not (ready := self.meet(name, skill, base, now, trail)):
                continue
            for there, place, amount in self.know(base, ready[0], trail) if base else [(ready[0], self.home, 1)]:
                if (name, place) not in self.barred:
                    yield there.do(Deed(name, what, 1, place), self.price(name), ready[1]), place, amount
        if what in self.rules["seek"] and ("seek", what) not in self.barred:
            yield now.do(Deed("seek", what), self.price("seek")), now.position, self.rules["guess"]

    def be(self, place, now, trail):
        """Get to another world."""
        if now.where == place:
            return now
        options = []
        for name, skill in self.skills.items():
            if skill["gives"] != "in:"+place:
                continue
            base = next(need.split(":")[1] for need in skill["needs"] if need.startswith("known:"))
            if not (ready := self.meet(name, skill, base, now, trail)):
                continue
            for there, at, _ in self.know(base, ready[0], trail):
                if not {(name, at), (name, None)} & self.barred:
                    options.append(replace(there.do(Deed(name, place, 1, at), self.price(name), ready[1]), where=place))
        return self.best(options)


def pack(state, able, stored, carried):
    """What to take along out of the chests before he sets out: everything the deeds away from home need, and that he has already."""
    wanted = Counter()
    for deed, takes in zip(state.deeds, state.takes):
        if deed.skill not in able or deed.skill in ("make", "dig"):
            break
        for item, n in takes:
            wanted[item] = max(wanted[item], n)
    return {item: min(n-carried.get(item, 0), stored[item]) for item, n in wanted.items() if n > carried.get(item, 0) and stored.get(item)}


def clusters(places, apart=24):
    """Put places close to each other together, as (the one with the most, the sum). The nearest first, as they came."""
    groups = []
    for place, n in places:
        group = next((g for g in groups if any(dist(place, p) <= apart for p, _ in g)), None)
        groups.append([(place, n)]) if group is None else group.append((place, n))
    return [(max(g, key=lambda e: e[1])[0], sum(n for _, n in g)) for g in groups]
