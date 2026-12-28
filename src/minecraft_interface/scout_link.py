"""A single subprocess for one alternating sequence of live scans and short walks."""
import asyncio
import json
import os


class ScoutLink:
    def __init__(self, bridge, cache, *, work=False):
        self.bridge, self.cache = bridge, cache
        self.mode = "--work" if work else "--scout"
        self.process = self.login = None

    def patience(self, request):
        """Seconds to wait for an answer. The adapter has a limit of its own for every action, and that one must run out first."""
        if self.process is None:
            return 410
        return 130 if request["action"] in ("excavate", "burrow", "emerge") else 40

    async def exchange(self, request):
        async with asyncio.timeout(self.patience(request)):
            if self.process is None:
                env = {k:v for k,v in os.environ.items() if k not in {"DEBUG","NODE_DEBUG","NODE_OPTIONS"}}
                self.process = await asyncio.create_subprocess_exec(
                    "node", str(self.bridge), str(self.cache), self.mode, env=env,
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL, umask=0o077, limit=256*1024)
            proc = self.process
            proc.stdin.write(json.dumps(request).encode() + b"\n")
            await proc.stdin.drain()
            events = [self.login] if self.login else []
            while True:
                line = await proc.stdout.readline()
                if not line:
                    raise RuntimeError("Scouting connection ended unexpectedly")
                event = json.loads(line)
                kind = event["event"]
                if event["v"] != 1 or kind not in ("login","ready","step","end"):
                    raise RuntimeError("Invalid scouting event")
                if self.mode == "--scout" or kind == "end":
                    print(json.dumps(event), flush=True)
                if kind == "login":
                    if events:
                        raise RuntimeError("Unexpected second login")
                    self.login = event
                if kind == "end":
                    if "failure" in event["result"]:
                        await proc.wait()
                        self.process = self.login = None
                        return events + [event]
                    raise RuntimeError("Scouting disconnected")
                if kind == "step":
                    # Reuse the real login and normalize the action boundary for verify().
                    return events + [dict(event,event="end")]
                events.append(event)

    async def close(self):
        proc, self.process, self.login = self.process, None, None
        if proc is None:
            return
        try:
            proc.stdin.close()
            async with asyncio.timeout(7):
                tail = await proc.stdout.read()
                code = await proc.wait()
            if code or not tail or json.loads(tail.splitlines()[-1]).get("result") != {"closed": True}:
                raise RuntimeError("Scouting disconnect unconfirmed")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
