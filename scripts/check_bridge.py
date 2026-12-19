"""Check the Python/Node contract with an in-process fake player inside Node."""
import asyncio
import tempfile
from minecraft_interface.player import BRIDGE, exchange, verify


async def check():
    with tempfile.TemporaryDirectory() as cache:
        for action in ("inspect", "survey", "walk"):
            request = dict(v=1, config=dict(username="fixture", auth_ui="terminal"),
                           action=action, direction="north", blocks=5)
            events = await exchange(request, cache, BRIDGE.with_name("simulate.cjs"))
            if not verify(request, events):
                raise RuntimeError(f"Simulation failed for {action}")
    print("PASS: simulated inspect, survey and walk")


if __name__ == "__main__":
    asyncio.run(check())
