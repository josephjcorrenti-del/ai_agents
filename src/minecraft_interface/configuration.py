"""Resolve private deployment records without implicit defaults or example fallback."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

class Configuration(dict):
    knowledge = None
    _binding = None
    _trial = False
    _managed = False
    _commander = None
    inference = None  # Which model may be asked, when this machine has one.

    def matches(self):
        return self._binding is not None and all(self.get(k) == v for k, v in self._binding.items())

    @property
    def trial(self):
        return self._trial and self.matches()

    @property
    def managed(self):
        return self._managed and self.matches()

    @property
    def commander(self):
        """Username of the one player whose chat requests are obeyed."""
        return self._commander if self.trial else None


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_]+", value):
        raise ValueError("Invalid configuration identifier")
    return value


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate configuration key")
        result[key] = value
    return result


def read(directory, name):
    return json.loads((directory / (name + ".json")).read_text(), object_pairs_hook=unique)


def arguments(parser):
    parser.add_argument("--config-dir", type=Path, default=ROOT / "config")
    parser.add_argument("--experiment", required=True, type=identifier)
    parser.add_argument("--player", required=True, type=identifier)


def resolve(directory, experiment, player):
    experiment, player = identifier(experiment), identifier(player)
    exp = read(directory, "experiments")[experiment]
    server_id = identifier(exp["server"])
    server = read(directory, "servers")[server_id]
    identity = read(directory, "players")[player]
    policy = read(directory, "authorization").get(experiment, {}).get(player, {})
    config = Configuration({k: server[k] for k in ("host", "port", "version")})
    config.update({k: identity[k] for k in ("username", "auth_ui")})
    config["world"] = exp["world"]
    for key in ("chunk_memory", "excavation"):
        if key in exp:
            config[key] = exp[key]
    from .player import validate
    validate(config)
    identifier(config["world"])
    agent = identity.get("agent")
    from minecraft_knowledge.resolver import resolve as resolve_knowledge
    from minecraft_knowledge.watch import Watch
    config.knowledge = resolve_knowledge(config["version"], world=config["world"],
                                         agent=None if agent is None else identifier(agent))
    config.watch = Watch(lambda: resolve_knowledge(config["version"], world=config["world"], agent=agent))
    config.experiment = experiment
    config.player = player
    config.directory = directory.resolve()
    config.inference = read(directory, "inference") if (directory / "inference.json").exists() else None
    config.folder = Path(server["directory"]).expanduser().resolve() if server.get("directory") else None
    # Grants bind the full resolved identity, not just mutable lookup names.
    bound = {k: config[k] for k in ("host", "port", "version", "world", "username")}
    bound["server"] = server_id
    if policy.get("binding") == bound:
        config._binding = {k: v for k, v in bound.items() if k != "server"}
        config._trial = policy.get("trial") is True
        speaker = policy.get("commands_from")
        if speaker is not None:
            config._commander = read(directory, "players")[identifier(speaker)]["username"]
            if config._commander.casefold() == config["username"].casefold():
                raise ValueError("An agent cannot take orders from itself")
        config._managed = policy.get("start") is True and config.folder is not None
    return config


def from_args(args):
    try:
        return resolve(args.config_dir, args.experiment, args.player)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid or missing deployment record") from exc
