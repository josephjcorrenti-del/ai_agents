"""Check the Python/Node contract with an in-process fake player inside Node."""
import asyncio
import tempfile
from minecraft_interface.player import BRIDGE, exchange, verify
from minecraft_agent_core.routes import detour
from minecraft_agent_core.live_travel import LiveTravel
from minecraft_agent_core.gather import Gather
from minecraft_agent_core.crafting import CraftTable
from ai_agent_core.task_core import State


async def check():
    with tempfile.TemporaryDirectory() as cache:
        for action in ("inspect", "survey", "resources", "walk", "navigate"):
            request = dict(v=1, config=dict(username="fixture", auth_ui="terminal"),
                           action=action, direction="north", blocks=5)
            if action == "navigate":
                request["plan"] = {"path": [[0, 0], [0, -1], [0, -2]], "y": 64}
            events = await exchange(request, cache, BRIDGE.with_name("simulate.cjs"))
            if not verify(request, events):
                raise RuntimeError(f"Simulation failed for {action}")
        request["obstacle"] = True
        request["plan"]["survey_time"] = "original"
        simulation = BRIDGE.with_name("simulate.cjs")
        stopped = await exchange(request, cache, simulation)
        alternate = detour(request["plan"], stopped, "new")
        if not alternate or len(alternate["path"]) != 5:
            raise RuntimeError("Expected a four-step detour")
        request["plan"] = alternate
        if not verify(request, await exchange(request, cache, simulation)):
            raise RuntimeError("Detour failed")

        async def command(action, plan):
            task_request = dict(v=1, config=request["config"], action=action, plan=plan,
                                obstacle=action != "survey", keepPosition=True)
            events = await exchange(task_request, cache, simulation)
            return verify(task_request, events), events

        task = LiveTravel((0, -2), command)
        if await task.execute() != State.SUCCEEDED or task.run.retries != 1:
            raise RuntimeError("Travel task did not verify the detour on re-login")

    for item in ("red_sand", "sand"):
        with tempfile.TemporaryDirectory() as sandbox:
            await check_gather(item, sandbox, simulation)
        with tempfile.TemporaryDirectory() as sandbox:
            await check_gather(item, sandbox, simulation, ground=True)
    with tempfile.TemporaryDirectory() as sandbox:
        async def craft_command(action, plan):
            request = dict(v=1, config=dict(username="fixture", auth_ui="terminal"),
                           action=action, plan=plan, craftTrial=True)
            events = await exchange(request, sandbox, simulation)
            return verify(request, events), events

        table = CraftTable(craft_command, None, 2)
        if await table.execute() != State.SUCCEEDED or table.run.steps != 5:
            raise RuntimeError("Crafting did not verify both inventory changes")
        if table.stock != {"sand": 1, "crafting_table": 2}:
            raise RuntimeError("Unexpected final table count")
        repeat = CraftTable(craft_command, None, 2)
        if await repeat.execute() != State.SUCCEEDED or repeat.run.steps != 1:
            raise RuntimeError("Repeated command did not stop after inspection")
    with tempfile.TemporaryDirectory() as sandbox:
        from minecraft_agent_core.crafting import CraftOrder
        actions = []

        async def pick_command(action, plan):
            actions.append(action)
            req = dict(v=1, config=dict(username="fixture", auth_ui="terminal"),
                       action=action, plan=plan, pickTrial=True)
            events = await exchange(req, sandbox, simulation)
            return verify(req, events), events

        repeat_pick = False
        for n in (1, 1, 2):
            actions.clear()
            order = CraftOrder(pick_command, None, n, "wooden_pickaxe")
            if await order.execute() != State.SUCCEEDED or order.stock["wooden_pickaxe"] != n:
                raise RuntimeError("Pickaxe order failed")
            if order.stock["crafting_table"] != 1 or order.stock["sand"] != 1:
                raise RuntimeError("Incorrect station consumption")
            if n == 2 and actions != ["inspect", "craft", "inspect"]:
                raise RuntimeError("Expected table reuse")
            if n == 1 and actions.count("place") != (0 if repeat_pick else 1):
                raise RuntimeError("Unexpected placement")
            if n == 1 and repeat_pick and actions != ["inspect"]:
                raise RuntimeError("Repeated order spent supplies")
            repeat_pick = True
    with tempfile.TemporaryDirectory() as sandbox:
        async def mine_command(action, plan):
            req = dict(v=1, config=dict(username="fixture", auth_ui="terminal"),
                       action=action, plan=plan, pickTrial=True, mineTrial=True)
            events = await exchange(req, sandbox, simulation)
            return verify(req, events), events

        gather = Gather(mine_command, "cobblestone", 3)
        if await gather.execute() != State.SUCCEEDED or len(gather.collected) != 3:
            raise RuntimeError("Mining order failed")
        order = CraftOrder(mine_command, None, 1, "stone_pickaxe")
        if await order.execute() != State.SUCCEEDED or order.stock != dict(
                wooden_pickaxe=1, stone_pickaxe=1, oak_planks=3, crafting_table=1):
            raise RuntimeError(f"Stone production failed {order.phase} {order.stock}")
        print("PASS: three equipped stone cuts, pickup, wear and stone pickaxe at existing table")
    from minecraft_interface.scout_link import ScoutLink
    with tempfile.TemporaryDirectory() as sandbox:
        link = ScoutLink(simulation, sandbox)
        try:
            pid = None
            for i in range(11):
                z = -(i//2)
                action = "navigate" if i%2 else "resources"
                plan = dict(path=[[0,z],[0,z-1]],y=64,daylightOnly=True,minimumHealth=20) if i%2 else dict(sweep=True)
                req = dict(v=1, config=dict(username="fixture",auth_ui="terminal"),action=action,plan=plan)
                events = await link.exchange(req)
                if not verify(req,events) or (pid and link.process.pid != pid):
                    raise RuntimeError("Scout connection changed or action unverified")
                pid = link.process.pid
                if not i%2 and events[-1]["result"]["survey"]["center"] != [0,64,z]:
                    raise RuntimeError("Stale scout position")
        finally:
            await link.close()
    print("PASS: eleven scout actions on one connection")
    print("PASS: simulated movement, detour, travel, both sand types, crafting, placement and reuse")


async def check_gather(item, sandbox, simulation, ground=False):
    async def gather_command(action, plan):
        request = dict(v=1, config=dict(username="fixture", auth_ui="terminal"), action=action,
                       plan=plan, sandTrial=item, groundTrial=ground, keepPosition=True)
        events = await exchange(request, sandbox, simulation)
        return verify(request, events), events

    gather = Gather(gather_command, item, 1)
    if await gather.execute() != State.SUCCEEDED or gather.run.steps != (3 if ground else 4):
        raise RuntimeError("Gather did not verify the pickup after reconnecting")


if __name__ == "__main__":
    asyncio.run(check())
