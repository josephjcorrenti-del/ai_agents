"""Ask a language model to choose from a list, whatever program runs it. It never acts and can only name something on the list."""
import asyncio
import json
import threading
import urllib.request
from dataclasses import dataclass
from time import monotonic


class Unavailable(Exception):
    """No usable answer. The one who asked goes on without it."""


@dataclass(frozen=True)
class Answer:
    choice: str
    reason: str
    seconds: float
    model: str


class Ollama:
    """Models that Ollama serves, here or on another machine. No setting that would make it load the model again:
    other programs may be using the same one."""
    def __init__(self, url, model, seconds=30):
        self.url, self.model, self.seconds = url.rstrip("/"), model, seconds

    def ask(self, system, question, options):
        """The parsed reply. Blocks for as long as it takes."""
        shape = dict(type="object", required=["reason", "choice"], properties=dict(
            reason=dict(type="string", maxLength=200), choice=dict(type="string", enum=list(options))))
        body = dict(model=self.model, stream=False, format=shape,
                    messages=[dict(role="system", content=system), dict(role="user", content=question)],
                    options=dict(temperature=0, seed=1, num_predict=120))
        request = urllib.request.Request(self.url+"/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=self.seconds) as reply:
            return json.loads(json.loads(reply.read(1 << 20))["message"]["content"])


PROVIDERS = {"ollama": Ollama}


def connect(settings, **limits):
    """The model that the private settings of this machine name, or None without any."""
    if not settings:
        return None
    if set(settings) != {"provider", "url", "model"} or settings["provider"] not in PROVIDERS or not all(isinstance(v, str) and v for v in settings.values()) \
            or not settings["url"].startswith(("http://", "https://")):
        raise ValueError("Inference settings need a known provider, a url and a model")
    return PROVIDERS[settings["provider"]](settings["url"], settings["model"], **limits)


async def choose(model, system, question, options):
    """Let the model choose one of `options`. Raises Unavailable when it is off, too slow or makes no sense."""
    loop, done, begun = asyncio.get_running_loop(), asyncio.Event(), monotonic()
    result = {}

    def work():
        try:
            result["reply"] = model.ask(system, question, options)
        except Exception as error:  # Whatever goes wrong there must not reach the agent.
            result["error"] = type(error).__name__
        try:
            loop.call_soon_threadsafe(done.set)
        except RuntimeError:
            pass  # The session has ended meanwhile.

    # A thread of its own, so that a slow answer does not hold up the end of the program.
    threading.Thread(target=work, daemon=True).start()
    try:
        await asyncio.wait_for(done.wait(), model.seconds)
    except TimeoutError:
        raise Unavailable("too slow") from None
    if "error" in result:
        raise Unavailable(result["error"])
    reply = result["reply"]
    if not isinstance(reply, dict) or reply.get("choice") not in options or not isinstance(reply.get("reason"), str):
        raise Unavailable("no usable answer")
    reason = " ".join("".join(c if c.isprintable() else " " for c in reply["reason"]).split())[:200]
    return Answer(reply["choice"], reason, round(monotonic()-begun, 1), model.model)
