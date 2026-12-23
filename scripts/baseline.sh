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
source_world="${1:?source world required}"
version="${2:?version required}"
seed="${3:?seed required}"
name="$(basename "$source_world")"
baseline="$root/baselines/$name"
branch="$root/experiments/$name-restore-test"
.venv/bin/python scripts/world_snapshot.py snapshot "$source_world" "$baseline" \
    --version "$version" --seed "$seed"
.venv/bin/python scripts/world_snapshot.py restore "$baseline" "$branch"
diff -qr --exclude=session.lock "$source_world" "$branch"
echo "PASS: baseline restored and compared to the stopped world."
