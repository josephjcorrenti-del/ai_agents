#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mountpoint -q /mnt/data || { echo "Missing data mount"; exit 1; }
root=/mnt/data/minecraft
if [[ ! -e "$root" && ! -L "$root" ]]; then
    sudo install -d -m 0700 -o "$(id -u)" -g "$(id -g)" "$root"
fi
[[ -O "$root" && -d "$root" && ! -L "$root" ]] || { echo "Check ownership of $root"; exit 1; }
mkdir -p "$root"/{baselines,backups,experiments}
source_world="$HOME/minecraft/servers/vanilla-26.4.1/experiment_001"
baseline="$root/baselines/experiment_001"
branch="$root/experiments/experiment_001-restore-test"
.venv/bin/python scripts/world_snapshot.py snapshot "$source_world" "$baseline" \
    --version 26.4.1 --seed -9190498017197142049
.venv/bin/python scripts/world_snapshot.py restore "$baseline" "$branch"
diff -qr --exclude=session.lock "$source_world" "$branch"
echo "PASS: baseline restored and compared to the stopped world."
