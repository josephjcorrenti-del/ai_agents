"""What speaks for and against each piece of work an agent could choose: need, interest, experience, curiosity, turn, risk and effort."""
from datetime import datetime, timezone

from minecraft_knowledge.names import label
from ai_agent_core.deciding import promise, weigh
from .initiative import Idea, pressing
from .mine import plenty

LIKE = {"tool": "make"}  # Kinds of work that are liked as much as another.


def choices(ideas, ores, wealth):
    """In the mine every ore is a choice of its own."""
    return [other for idea in ideas for other in ([Idea("mine", ore, 1, wealth.get(ore, 0)) for ore in ores] or [idea] if idea.kind == "mine" else [idea])]


def motives(idea, knowledge, diary, wealth, food, health=20, daylight=None, now=None):
    """How much there is of each motive for this, from 0 to 1. `food` is how much there is to eat, `daylight` how many minutes are left of it."""
    policy, now = knowledge.policy, now or datetime.now(timezone.utc)
    rules, kind, use = policy["deciding"], idea.kind, 1
    if kind == "mine":
        have = plenty(idea.goal, wealth, policy["mine"])
        need, use = 1-have, 1/max(1, have)
    elif kind == "stock":
        need = 1-idea.have/policy["initiative"]["stocks"][idea.goal]
    elif kind == "farm":
        need = 1-food/rules["food"]
    else:
        need = rules["use"].get(kind, 0)
    past = diary.results.get(f"{kind} {label(idea.goal)}".strip(), ()) if kind in rules["counts"] else ()
    last = diary.last.get(kind)
    danger = rules["risk"].get(kind, 0)*(1+(20-(20 if health is None else health))/10)
    if daylight is not None and kind in rules["outdoors"] and daylight < rules["dusk_minutes"]:
        danger = 1
    tried = diary.tried.get(f"{kind} {label(idea.goal)}".strip())
    chance = promise(past, diary.misses.get(idea.key, 0), (now-tried).total_seconds()/3600 if tried else 0, rules["fade_hours"])
    if kind in rules["counts"]:
        need *= chance  # What we need speaks for the work only as far as the work brings it.
    return dict(need=need, interest=liking(kind, policy), experience=chance*use,  # Ore we have heaps of is no great success.
               
                curiosity=policy["interests"]["exploring"]/(1+len(past)) if kind in rules["counts"] or kind == "explore" else 0,
                turn=1 if last is None else (now-last).total_seconds()/60/rules["turn_minutes"], risk=danger, effort=rules["effort"].get(kind, 0))


def liking(kind, policy):
    """How much he cares for this kind of work."""
    return policy["interests"][policy["timing"]["work"][LIKE.get(kind, kind)]["interest"]]


def rest_for(kind, minutes, policy):
    """How long to leave such work alone once it is done. Who likes it is back at it sooner. In the middle it is as long as the settings say."""
    return minutes if policy["deciding"]["mode"] == "turns" else minutes*min(2, max(.25, 2*(1-liking(kind, policy))))


def ranked(ideas, ores, knowledge, diary, wealth, food, fed, **facts):
    """What to do, the best first. What cannot wait stays in front, in the order it came."""
    hurry = [idea for idea in ideas if pressing(idea, fed, knowledge)]
    rest = choices([idea for idea in ideas if idea not in hurry], ores, wealth)
    found = weigh(rest, lambda idea: motives(idea, knowledge, diary, wealth, food, **facts), knowledge.policy["deciding"]["weights"])
    return hurry, found
