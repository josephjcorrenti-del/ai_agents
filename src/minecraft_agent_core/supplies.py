"""Read-only prerequisite planning for a vanilla crafting table."""
import argparse
import json
from pathlib import Path

from ai_agent_core.task_core import Task
from minecraft_interface.inventory import latest
from minecraft_interface.player import ROOT, validate
from minecraft_knowledge.vanilla_1_21_1 import PLANK_RECIPES, TABLE_PLANKS


def table_plan(stock):
    """Generate tasks in dependency order without changing the observed supplies."""
    if stock.get("crafting_table", 0):
        return {}
    needed = TABLE_PLANKS - sum(stock.get(name, 0) for name, _ in PLANK_RECIPES.values())
    tasks = {}
    inputs = []
    for raw, (product, batch) in PLANK_RECIPES.items():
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("goal", choices=["crafting_table"])
    parser.add_argument("--config", type=Path, default=ROOT / "config/mint.json")
    parser.add_argument("--dimension", default="overworld")
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text())
        validate(config)
        with (Path.home() / ".local/state/ai_agents/sessions.jsonl").open() as log:
            stamp, stock = latest(log, config, args.dimension)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Plan unavailable: {error}\n")
    print(f"Offline plan for {config['username']} in {config['world']} / {args.dimension}")
    print(f"Inventory at {stamp}: {stock}")
    tasks = table_plan(stock)
    if not tasks:
        print("Already held at the last observation.")
    for key, task in tasks.items():
        dependencies = ", ".join(sorted(task.prerequisites)) or "none"
        print(f"{key}: {task.objective} (requires {dependencies})")
    print("Preview only. No tasks executed.")


if __name__ == "__main__":
    main()
