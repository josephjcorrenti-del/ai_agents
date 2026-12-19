"""Check the Python/Node contract with an in-process fake player inside Node."""
import asyncio
import tempfile
from minecraft_interface.player import BRIDGE, exchange, verify
from minecraft_interface.plan import detour
from minecraft_agent_core.live_travel import LiveTravel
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
    print("PASS: simulated inspect, survey, resources, walk, navigate, detour and travel task")


if __name__ == "__main__":
    asyncio.run(check())
