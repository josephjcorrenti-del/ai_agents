"""Read-only prerequisite planning for a vanilla crafting table."""
from minecraft_interface.configuration import arguments, from_args
import argparse
import json
from pathlib import Path

from ai_agent_core.task_core import Task
from minecraft_interface.inventory import latest, totals
from minecraft_interface.resources import approaches
from minecraft_interface.player import ROOT, validate
from minecraft_knowledge.vanilla import DEFAULT, knowledge_for


def table_plan(stock, knowledge=None):
    """Generate tasks in dependency order without changing the observed supplies."""
    knowledge = knowledge or DEFAULT
    if stock.get("crafting_table", 0):
        return {}
    needed = knowledge.recipes["crafting_table"]["inputs"][0]["count"]
    needed -= sum(stock.get(name, 0) for name in knowledge.planks)
    tasks = {}
    inputs = []
    for raw, rule in knowledge.wood.items():
        product, batch = rule["product"], rule["made"]
        if needed <= 0:
            break
        used = min(stock.get(raw, 0), (needed + batch - 1) // batch)
        if used:
            inputs.append(f"{used} {raw} into {used * batch} {product}")
            needed -= used * batch
    if needed > 0:
        tasks["locate"] = Task("Find a tree with a suitable log", frozenset({"scout"}), 1)
        tasks["collect"] = Task("Collect one suitable log and verify pickup",
                                frozenset({"gather-log"}), 1, prerequisites=frozenset({"locate"}))
        inputs.append("one collected log into four planks")
    if inputs:
        tasks["planks"] = Task("Convert " + " and ".join(inputs), frozenset({"craft-planks"}),
                               len(inputs), prerequisites=frozenset(tasks.keys() & {"collect"}))
    tasks["table"] = Task("Craft one table from four planks", frozenset({"craft-table"}),
                          1, prerequisites=frozenset(tasks.keys() & {"planks"}))
    tasks["verify"] = Task("Confirm crafting_table in inventory", frozenset({"inspect"}),
                           1, prerequisites=frozenset({"table"}))
    return tasks


def table_readiness(stock, scan, knowledge=None):
    tasks = table_plan(stock, knowledge)
    if not tasks:
        return "Already held: crafting_table."
    if "locate" not in tasks:
        return "Inventory sufficient. Next: " + next(iter(tasks.values())).objective

    candidates = supported_logs(scan, knowledge)
    if not candidates:
        return "Blocked: no supported log observed at foot height in this 11x11 scan."
    options = approaches(dict(survey=scan["survey"], targets=candidates))
    if not options:
        return "Blocked: log observed but no level approach within ten steps."
    best = options[0]
    return (f"Candidate: {best['name']} at {best['position']} via {best['approach']} "
            f"({best['steps']} steps). Reach and harvest safety unverified.")


def supported_logs(scan, knowledge=None):
    tree_logs = (knowledge or DEFAULT).tree_logs
    logs = scan.get("logs")
    if not isinstance(logs, list):
        raise ValueError("Missing live log observations")
    survey = scan["survey"]
    x, y, z = survey["center"]
    candidates = []
    for item in logs:
        point = item.get("position") if isinstance(item, dict) else None
        if (not isinstance(point, list) or len(point) != 3
                or any(type(n) is not int for n in point)):
            raise ValueError("Invalid log position")
        a, b, c = point
        if (b != y or not 0 < max(abs(a-x), abs(c-z)) <= 5
                or survey["rows"][c-z+5][a-x+5] not in "#?+"):
            raise ValueError("Inconsistent log position")
        name = item.get("name")
        if isinstance(name, str) and name in tree_logs:
            candidates.append(item)
    return candidates


async def check_table(config, cache, execute):
    """Use inventory and terrain from a single fresh read-only connection."""
    events = []
    if await execute(config, "resources", "auto", cache, captured=events):
        return 1
    knowledge = knowledge_for(config)
    if events[1]["dimension"] != "overworld" or config["version"] != knowledge.version:
        raise ValueError(f"Table check requires the {knowledge.version} overworld")
    stock = totals(events[1]["state"]["inventory"])
    print(table_readiness(stock, events[-1]["result"], knowledge))
    print("Read-only check. No prerequisite executed.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("goal", choices=["crafting_table"])
    arguments(parser)
    parser.add_argument("--dimension", default="overworld")
    args = parser.parse_args()
    try:
        config = from_args(args)
        validate(config)
        with (Path.home() / ".local/state/ai_agents/sessions.jsonl").open() as log:
            stamp, stock = latest(log, config, args.dimension)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Plan unavailable: {error}\n")
    print(f"Offline plan for {config['username']} in {config['world']} / {args.dimension}")
    print(f"Inventory at {stamp}: {stock}")
    tasks = table_plan(stock, knowledge_for(config))
    if not tasks:
        print("Already held at the last observation.")
    for key, task in tasks.items():
        dependencies = ", ".join(sorted(task.prerequisites)) or "none"
        print(f"{key}: {task.objective} (requires {dependencies})")
    print("Preview only. No tasks executed.")


if __name__ == "__main__":
    main()
