# AI agents

Phase 0 prepares the development environment. First goal: Adam walks to Joe on an unmodified Minecraft server.

Run `bash scripts/setup.sh` from the checkout on Mint with Python 3.12 and venv support. The script creates .venv, installs the local package in editable mode using pip and runs tests. Pip may fetch setuptools. No server, model or system package is installed.

Repeat tests with `.venv/bin/python -m unittest discover -s tests -v`. Check a separate Java runtime with `JAVA_BIN=/path/to/java .venv/bin/python scripts/host_check.py`. A missing server runtime is advisory during development.

Start with [TODOs](docs/todo-list.md). Follow [decisions](docs/decisions.md), consult [discussion](docs/discussed.md) for pending items and [architecture](docs/architecture.md) for ownership.

## Offline Minecraft snapshots on Mint

Stop the server cleanly first. Run `bash scripts/baseline.sh` once for experiment_001. Only creation of /mnt/data/minecraft needs sudo. The script stores a world copy with a SHA-256 inventory and independently compares a restored branch. Seed and version come from the server log. The transient session lock is omitted. This does not back up server settings, credentials or the whitelist.

For later snapshots use a fresh destination with an existing parent.

```bash
.venv/bin/python scripts/world_snapshot.py snapshot "$HOME/minecraft/servers/vanilla-26.4.1/experiment_001" /mnt/data/minecraft/backups/run-02 --version 26.4.1 --seed -9190498017197142049
.venv/bin/python scripts/world_snapshot.py restore /mnt/data/minecraft/backups/run-02 /mnt/data/minecraft/experiments/run-02-check
```

Never launch an unverified copy. Interrupted operations may leave partial directories. Inspect them and use fresh target names. A file comparison does not test loading the world in Minecraft.

## Minecraft server status

With the server running, use the bound LAN address from Mint.

```bash
.venv/bin/python -m minecraft_interface.status 192.0.2.10
```

The optional --port defaults to 25565. This sends one Java Edition status request and an echo ping with a five-second overall timeout. The reported latency covers the echo only. A successful query confirms status connectivity. Login, movement, authentication and two simultaneous players require separate tests. The loopback unit test uses a simulated endpoint.
