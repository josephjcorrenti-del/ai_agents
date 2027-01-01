"""Choose between things worth doing. What counts for how much, and how much of it there is, come from outside."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Weighed:
    option: object
    score: float
    parts: dict  # What each motive adds, or takes away.

    def reason(self):
        """The motive that speaks for it most."""
        return max(self.parts, key=self.parts.get)


def weigh(options, motives, weights):
    """All options, the best first. `motives` tells for one how much of each motive there is, from 0 to 1. A weight below zero speaks against it.
    Of two that are equally good the one listed first wins, so the same situation always gives the same choice."""
    found = []
    for option in options:
        parts = {name: weights[name]*min(1, max(0, much)) for name, much in motives(option).items()}
        found.append(Weighed(option, sum(parts.values()), parts))
    return sorted(found, key=lambda w: -w.score)


def promise(results, misses=0, age=0, fade=1):
    """How likely it is to bring something, from 0 to 1, by what the last tries brought. Without any it may go either way.
    Luck does not last: after every `fade` of time since then, the `age`, it counts for half as much."""
    return .5 + ((sum(change > 0 for change in results)+1)/(len(results)+misses+2)-.5) * .5**(age/fade)
