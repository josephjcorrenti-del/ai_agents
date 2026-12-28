"""What a model is told before it chooses the next job. The facts are worked out here, because small models misjudge bare numbers."""
from collections import Counter

from minecraft_knowledge.names import label
from .initiative import Idea


def name(idea):
    return f"{idea.kind} {label(idea.goal)}".strip()


def choices(options, knowledge):
    """What may be chosen: all that is worth doing, and in the mine whatever we look for there."""
    found = list(options)
    if any(idea.kind == "mine" for idea in options):
        found += [Idea("mine", ore) for ore in knowledge.policy["mine"]["wants"]]
    return {name(idea): idea for idea in reversed(found)}  # Of two with one name the first stays.


def amounts(stock, knowledge):
    """How much there is and should be of everything we keep in store, by name."""
    policy = knowledge.policy
    wants = {goal: least for goal, least in policy["initiative"]["stocks"].items()}
    wants |= policy["mine"]["wants"]
    found = {}
    for goal, least in wants.items():
        same = policy["initiative"]["same"].get(goal)
        found[label(goal).removeprefix("raw ")] = sum(stock.get(n, 0) for n in {*knowledge.members(goal), *([same] if same else [])}), least
    eat = policy["food"]
    found["food"] = sum(stock.get(n, 0) for n in eat["eat"]), eat["carry"]
    for tool in policy["initiative"]["tools"]:
        found[label(tool)] = stock.get(tool, 0), 1
    return found


def listed(stock, most=6):
    return ", ".join(f"{n} {label(item)}" for item, n in Counter(stock).most_common(most))


def question(options, knowledge, stock, outposts, results, misses, sky, free):
    """The situation and the list of jobs. `stock` is everything we have, with ingots counted as ore. `outposts` tells what lies in each."""
    rules, lines = knowledge.policy["advice"], []
    have = amounts(stock, knowledge)
    lines.append("Short of: " + (", ".join(f"{n} ({'none' if not there else f'{there} of {least}'})" for n, (there, least) in have.items() if there < least) or "nothing"))
    lines.append("Enough of: " + (", ".join(n for n, (there, least) in have.items() if there >= least) or "nothing"))
    lines += [f"In the {place}: {listed(held)}" for place, held in outposts.items() if held]
    lines += [f"Now: {sky}", f"Bag: {free} places free", "Jobs:"]
    for key, idea in options.items():
        told = rules["gives"][idea.kind].replace("{item}", label(idea.goal).removeprefix("raw "))
        if past := results.get(key):
            told += ". Last tries changed our store by " + ", ".join(f"{n:+d}" for n in past)
        elif n := misses.get(idea.key):
            told += f". The last {n} tries came to nothing" if n > 1 else ". The last try came to nothing"
        lines.append(f"- {key}: {told}")
    return "\n".join(lines)
