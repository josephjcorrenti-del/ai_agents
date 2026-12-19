#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
.venv/bin/python -m unittest discover -s tests
(
  cd adapters/mineflayer
  npm ci --ignore-scripts --no-fund --no-audit
  npm audit --audit-level=moderate
  npm test
)
.venv/bin/python scripts/check_bridge.py
