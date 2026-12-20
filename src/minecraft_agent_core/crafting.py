"""Bounded inventory crafting. Reconcile each mutation before planning another."""
from ai_agent_core.task_core import Task, TaskBlocked, TaskRun
from minecraft_interface.inventory import totals
from minecraft_knowledge.vanilla_1_21_1 import PLANK_RECIPES, TABLE_PLANKS
from .approach import Approach
from .explore import Explore
from .gather import Gather
from .recall import Sighting


def next_recipe(stock, quantity=1):
    """Return (ingredient, units, product, yield) for one inventory craft."""
    if stock.get("crafting_table", 0) >= quantity:
        return None
    for product, _ in PLANK_RECIPES.values():
        if stock.get(product, 0) >= TABLE_PLANKS:
            return product, TABLE_PLANKS, "crafting_table", 1
    for raw, (product, batch) in PLANK_RECIPES.items():
        if stock.get(raw, 0) and stock.get(product, 0) + batch * stock[raw] >= TABLE_PLANKS:
            return raw, 1, product, batch
    if sum(stock.get(p, 0) for p, _ in PLANK_RECIPES.values()) >= TABLE_PLANKS:
        raise TaskBlocked("Mixed planks require a matching stack in this adapter")
    return "oak_log", 1, "oak_planks", 4


def change(stock, recipe):
    raw, used, product, made = recipe
    result = stock.copy()
    result[raw] -= used
    if not result[raw]:
        del result[raw]
    result[product] = result.get(product, 0) + made
    return result


class CraftTable:
    def __init__(self, command, memory, quantity=1):
        if type(quantity) is not int or not 1 <= quantity <= 4:
            raise ValueError("Table target must be 1 to 4")
        self.quantity = quantity
        self.command, self.memory = command, memory
        self.phase = "inspect"
        self.stock = self.expected = self.health = self.target = None
        self.searched = self.done = False
        self.actions = frozenset({"inspect", "craft", "resources", "navigate", "up",
                                  "down", "harvest", "confirm-harvest"})
        self.run = TaskRun(Task(f"Have at least {quantity} crafting_table in inventory",
                                self.actions, 24 + 6 * (quantity - 1)))

    async def execute(self):
        return await self.run.execute(self.step, lambda: self.done, capabilities=self.actions)

    async def checked(self, action, plan):
        passed, events = await self.command(action, plan)
        if not passed:
            reason = events[-1]["result"].get("failure") if events else None
            if reason in ("daylight-required", "recipe-unavailable", "craft-blocked"):
                raise TaskBlocked(reason)
            raise RuntimeError(f"{action} unconfirmed ({reason}). Inspect before retrying")
        ready = events[1]
        state = ready["state"]
        if (ready["dimension"] != "overworld" or state["health"] <= 0 or
                (self.health is not None and state["health"] < self.health)):
            raise RuntimeError("Health or dimension changed")
        if action == "resources" and totals(state["inventory"]) != self.stock:
            raise TaskBlocked("Inventory changed while scouting. Recheck before harvesting")
        self.health = state["health"]
        return passed, events

    def detect(self, scan):
        center = tuple(scan["survey"]["center"])
        logs = [entry for entry in scan["logs"] if entry["name"] == "oak_log"]
        if logs:
            self.target = Sighting("oak_log", tuple(logs[0]["position"]), center, "live")
        return logs

    async def step(self):
        if self.phase == "inspect":
            _, events = await self.checked("inspect", None)
            self.stock = totals(events[1]["state"]["inventory"])
            if self.expected is not None and self.stock != self.expected:
                raise RuntimeError("Inventory changed on reconnect. No further crafting")
            held = self.stock.get("crafting_table", 0)
            recipe = next_recipe(self.stock, self.quantity)
            if recipe is None:
                self.done = True
                return f"Verified {held}/{self.quantity} crafting_table in inventory"
            raw, used, product, made = recipe
            if self.stock.get(raw, 0) < used:
                if self.searched:
                    raise TaskBlocked(f"Verified {held}/{self.quantity} tables. Wood search budget reached")
                self.searched = True
                self.phase = "search"
                self.child = Explore(self.checked, self.memory, detect=self.detect)
                return "Need one oak log. Starting bounded search"
            self.phase = "craft"
            self.expected = change(self.stock, recipe)
            self.plan = dict(before=self.stock, after=self.expected, ingredient=raw,
                             used=used, product=product, made=made, minimumHealth=self.health)
            return f"Have {held}/{self.quantity} tables. Plan {used} {raw} into {made} {product}"
        if self.phase == "craft":
            await self.checked("craft", self.plan)
            self.phase = "inspect"
            return "Craft completed. Reconnecting to verify inventory"

        detail = await self.child.step()
        if self.phase == "search" and self.child.finished:
            if not self.target:
                raise TaskBlocked(self.child.report)
            self.phase = "approach"
            self.child = Approach(self.checked, lambda: self.target)
        elif self.phase == "approach" and self.child.done:
            self.phase = "gather"
            self.child = Gather(self.checked, "oak_log", 1)
        elif self.phase == "gather":
            if self.child.phase == "harvest":
                self.child.target["expectedStock"] = self.stock
                x, y, z = self.target.position
                if self.child.target["target"] != [x, y + (2 if self.child.target.get("upper") else 1), z]:
                    raise TaskBlocked("Oak target changed before harvest")
            if self.child.collected:
                self.expected = dict(self.stock, oak_log=1)
                self.phase = "inspect"
        return detail
