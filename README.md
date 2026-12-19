# AI agents

Phase 0 prepares the development environment. First goal: Adam walks to Joe on an unmodified Minecraft server.

Run `bash scripts/setup.sh` from the checkout on Mint with Python 3.12 and venv support. The script creates .venv, installs the local package in editable mode using pip and runs tests. Pip may fetch setuptools. No server, model or system package is installed.

Repeat tests with `.venv/bin/python -m unittest discover -s tests -v`. Check a separate Java runtime with `JAVA_BIN=/path/to/java .venv/bin/python scripts/host_check.py`. A missing server runtime is advisory during development.

Start with [TODOs](docs/todo-list.md). Follow [decisions](docs/decisions.md), consult [discussion](docs/discussed.md) for pending items and [architecture](docs/architecture.md) for ownership.
