"""Check the Python/Node contract with an in-process fake player inside Node."""
import asyncio
import tempfile
from minecraft_interface.player import BRIDGE, exchange, verify
from minecraft_interface.plan import detour


async def check():
    with tempfile.TemporaryDirectory() as cache:
        for action in ("inspect", "survey", "walk", "navigate"):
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
    print("PASS: simulated inspect, survey, walk, navigate and detour")


if __name__ == "__main__":
    asyncio.run(check())
