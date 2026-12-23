"""Compare feasible actions in step-equivalent units. Infeasible actions stay out."""
from dataclasses import dataclass


def rank(metrics, priorities):
    """Lexicographic preference over already feasible candidates; lower is better."""
    return tuple(metrics[key] for key in priorities)


@dataclass(frozen=True)
class Estimate:
    travel: float
    effort: float
    risk: float
    yield_estimate: float
    confidence: float = 1
    pickup: float = 1

    def cost(self):
        value = self.yield_estimate * self.confidence * self.pickup
        return (self.travel + self.effort + self.risk) / value if value > 0 else float("inf")
