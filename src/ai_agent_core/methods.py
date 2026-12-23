"""Choose methods for named situations. Data supplies the strategy, callers supply facts and skills."""
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Method:
    id: str
    use: str
    settings: Mapping


class NoMethod(Exception):
    """Nothing applies, or the preferred applicable method has no budget left."""
    def __init__(self, situation, exhausted=None):
        super().__init__(f"No method for {situation}" if exhausted is None else f"{exhausted} budget exhausted")
        self.situation, self.exhausted = situation, exhausted


class Strategy:
    """Ordered alternatives per situation. Budgets last for the lifetime of one task."""
    def __init__(self, methods, responses, *, budgets=None):
        self.methods, self.responses = methods, responses
        self.budgets = dict(budgets or {})
        self.used = Counter()

    def remaining(self, name):
        limit = self.budgets.get(name, self.methods[name].get("budget"))
        return float("inf") if limit is None else limit - self.used[name]

    def choose(self, situation, facts=frozenset()):
        """The first applicable method wins. An exhausted one stops the task, never skips ahead."""
        for name in self.responses.get(situation, ()):
            rule = self.methods[name]
            if not set(rule.get("requires", ())) <= set(facts):
                continue
            linked = rule.get("needs_budget_of")
            for limited in (name, linked):
                if limited is not None and self.remaining(limited) <= 0:
                    raise NoMethod(situation, limited)
            self.used[name] += 1
            return Method(name, rule["use"], rule)
        raise NoMethod(situation)
