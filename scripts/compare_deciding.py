"""Play the same days taking turns as before, the same with rest by interest, and weighing, and compare what came of it. A model of the work with made-up luck, no Minecraft."""
import argparse
import json
import random
import statistics
from collections import Counter
from datetime import datetime, timedelta, timezone

from ai_agent_core.inference_core import connect
from minecraft_agent_core import advice
from minecraft_agent_core.initiative import fed, ideas, pressing
from minecraft_agent_core.mine import shortage
from minecraft_agent_core.motives import liking, ranked, rest_for
from minecraft_knowledge.names import label
from minecraft_knowledge.resolver import resolve

# For each kind: minutes it takes, and for what it brings how often and how much. Close to what the agents brought home in the last days of 2026.
ORES = {"coal": (.63, 12), "raw_iron": (.62, 14), "raw_copper": (.3, 28), "diamond": (.54, 5), "redstone": (.6, 25)}
MINUTES = dict(mine=14, farm=7, trees=6, explore=15, tidy=2, press=2, sort=4, smelt=3, make=3, tool=2, stock=10)
USES = dict(coal=5, raw_iron=3, raw_copper=2, diamond=.3, redstone=2)  # What is used up in an hour.


class Notes:
    """A diary on the clock of the model."""
    def __init__(self, clock):
        self.clock, self.due, self.misses, self.last, self.results, self.tried = clock, {}, {}, {}, {}, {}

    def rests(self, key):
        return key in self.due and self.clock[0] < self.due[key]


def asked(model, knowledge, options, stock, notes):
    """What the model picks, or None when it gives no usable answer."""
    jobs = advice.choices(options, knowledge)
    if len(jobs) < 2:
        return options[0]
    text = advice.question(jobs, knowledge, stock, {}, notes.results, notes.misses, "day", 20)
    rules = knowledge.policy["advice"]
    try:
        reply = model.ask(rules["system"].replace("{name}", knowledge.policy["requests"]["name"]), text, list(jobs))
        return jobs[reply["choice"]]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def play(knowledge, way, seed, hours, luck, model=None):
    weighing, eager = way == "weighing", way != "turns"
    failed, pick = 0, random.Random(seed+10**6)
    rng, clock = random.Random(seed), [datetime(2027, 1, 1, tzinfo=timezone.utc)]
    notes, wants = Notes(clock), knowledge.policy["mine"]["wants"]
    stock = Counter({ore: int(most*rng.uniform(.2, 1.2)) for ore, most in wants.items()} | {"bread": rng.randint(0, 30), "$log": 40, "oak_log": 40, "wheat_seeds": 20})
    end, short, trips, empty, spent, hungry, steps = clock[0]+timedelta(hours=hours), 0, 0, 0, Counter(), 0, 0
    while clock[0] < end:
        found = ideas(Counter(stone_pickaxe=1, iron_sword=1), stock, True, knowledge, notes, lambda *_: False, shortage(stock, knowledge.policy["mine"]), trees=True,
                      press="wheat" if rng.random() < .2 else None, sort="cobblestone" if rng.random() < .1 else None, smelt="raw_iron" if rng.random() < .15 else None)
        if weighing and found:
            hurry, others = ranked(found, [*wants], knowledge, notes, stock, stock["bread"], fed(stock, knowledge), now=clock[0])
            found = [*hurry, *(w.option for w in others)]
        if way in ("model", "by chance") and found and not pressing(found[0], fed(stock, knowledge), knowledge):
            # Nobody asks a model whether to eat. The same holds for the live agents.
            if way == "by chance":
                found = [pick.choice(list(advice.choices(found, knowledge).values()))]
            elif choice := asked(model, knowledge, found, stock, notes):
                found = [choice]
            else:
                failed += 1
        idea, minutes = (found[0], MINUTES[found[0].kind]) if found else (None, 5)
        if idea:
            notes.last[idea.kind] = clock[0]
            spent[idea.kind] += minutes
            if idea.kind == "mine":
                chance, much = luck.get(idea.goal, ORES.get(idea.goal, (.5, 8)))
                got = rng.randint(1, 2*much) if rng.random() < chance else 0
                stock[idea.goal] += got
                trips, empty = trips+1, empty+(not got)
                key = f"mine {label(idea.goal)}"
                notes.results[key] = [*notes.results.get(key, ()), got][-4:]
                notes.tried[key] = clock[0]
            elif idea.kind == "farm":
                stock["bread"] += rng.randint(8, 20)
            rest = knowledge.policy["initiative"]["rest_minutes" if idea.kind in ("explore", "trees") else "every_minutes"]
            notes.due[idea.key] = clock[0]+timedelta(minutes=minutes+(rest_for(idea.kind, rest, knowledge.policy) if eager and idea.kind not in ("explore", "trees") else rest))
        clock[0] += timedelta(minutes=minutes)
        for item, rate in (*USES.items(), ("bread", 2)):
            if stock[item] and rng.random() < (use := rate*minutes/60)-int(use)+0:
                stock[item] -= 1
            stock[item] = max(0, stock[item]-int(rate*minutes/60))
        steps += minutes
        short += minutes*sum(max(0, 1-stock[ore]/most) for ore, most in wants.items())/len(wants)
        hungry += minutes*(not stock["bread"])
    joy = sum(n*liking(kind, knowledge.policy) for kind, n in spent.items())/max(1, sum(spent.values()))
    return dict(short=short/steps, empty=empty/max(1, trips), trips=trips, hungry=hungry/steps, liked=joy, failed=failed), spent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--from-day", type=int, default=0, help="other days, to check what was tuned on the first ones")
    parser.add_argument("--hours", type=int, default=12)
    parser.add_argument("--model", type=json.loads, help='the settings of a model that plays too, such as {"provider": "ollama", "url": "http://localhost:11434", "model": "qwen2.5:3b"}')
    parser.add_argument("--agent", choices=("adam", "eve"), help="only this one")
    args = parser.parse_args()
    model = connect(args.model)
    ways = ("turns", "turns, rest by interest", "by chance", *(["model"] if model else []), "weighing")
    for who in [args.agent] if args.agent else ("adam", "eve"):
        knowledge = resolve(agent=who)
        for title, luck in (("usual luck", {}), ("no diamonds and no copper left", {"diamond": (.05, 3), "raw_copper": (.05, 5)})):
            print(f"{who}, {title}")
            better = {}
            for way in ways:
                days = []
                for seed in range(args.from_day, args.from_day+args.days):
                    days.append(play(knowledge, way, seed, args.hours, luck, model))
                    if way == "model":  # Slow, so that one can look in on it.
                        print(f"  day {seed} with the model: missing in store {days[-1][0]['short']:.0%}", flush=True)
                sums = {key: statistics.mean(day[0][key] for day in days) for key in days[0][0]}
                time = sum((day[1] for day in days), Counter())
                better[way] = [day[0]["short"] for day in days]
                print(f"  {way:23}  missing in store {sums['short']:.0%}, mining trips {sums['trips']:.1f} a day, {sums['empty']:.0%} of them for nothing, nothing to eat {sums['hungry']:.0%}, liking {sums['liked']:.2f}{', no answer %.0f times' % sum(day[0]['failed'] for day in days) if way == 'model' else ''} |",
                      ", ".join(f"{kind} {n/sum(time.values()):.0%}" for kind, n in time.most_common(6)), flush=True)
            for other in [way for way in ways[1:] if way != "weighing"]:
                gains = [a-b for a, b in zip(better[other], better["weighing"])]
                print(f"  weighing against {other}: less missing {sum(g > 0 for g in gains)} times and more {sum(g < 0 for g in gains)} times, on average {statistics.mean(gains):+.1%} ± {2*statistics.stdev(gains)/len(gains)**.5:.1%}")


if __name__ == "__main__":
    main()
