"""Offline world snapshots for a Linux Minecraft host."""
import argparse
import fcntl
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path


def inventory(root):
    """Include empty directories. The server owns its transient session lock."""
    if root.is_symlink() or not (root / "level.dat").is_file():
        raise ValueError(f"Expected a world containing level.dat in {root}")
    entries = {}
    for path in root.rglob("*"):
        name = path.relative_to(root).as_posix()
        if name == "session.lock":
            continue
        if path.is_symlink():
            raise ValueError(f"Unexpected link: {path}")
        if path.is_dir():
            entries[name] = None
        elif path.is_file():
            with path.open("rb") as stream:
                entries[name] = hashlib.file_digest(stream, "sha256").hexdigest()
        else:
            raise ValueError(f"Unexpected file type: {path}")
    return entries


def copy_verified(source, target, expected):
    if source.resolve() in target.resolve().parents:
        raise ValueError("Destination must be outside the source")
    def ignore_lock(directory, names):
        return ["session.lock"] if Path(directory) == source else []

    shutil.copytree(source, target, symlinks=True, ignore=ignore_lock)
    if inventory(target) != expected:
        raise ValueError(f"Verification failed for {target}")


def snapshot(source, destination, version, seed):
    if source.resolve() == destination.resolve() or source.resolve() in destination.resolve().parents:
        raise ValueError("Snapshot must be outside the world")
    lock_path = source / "session.lock"
    if lock_path.is_symlink():
        raise ValueError("Unexpected session lock link")
    with lock_path.open("r+b") as lock:
        fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        entries = inventory(source)
        destination.mkdir(mode=0o700)
        copy_verified(source, destination / "world", entries)
        record = dict(world=source.name, version=version, seed=str(seed),
                      created=datetime.now(timezone.utc).isoformat(), entries=entries)
        (destination / "manifest.json").write_text(json.dumps(record, indent=2, sort_keys=True))
    print(f"Verified snapshot: {destination}")


def restore(snapshot_dir, target):
    record = json.loads((snapshot_dir / "manifest.json").read_text())
    source = snapshot_dir / "world"
    if inventory(source) != record["entries"]:
        raise ValueError("Snapshot failed verification before restore")
    copy_verified(source, target, record["entries"])
    print(f"Verified restore: {target}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("snapshot", "restore"):
        command = commands.add_parser(name)
        command.add_argument("source", type=Path)
        command.add_argument("target", type=Path)
        if name == "snapshot":
            command.add_argument("--version", required=True)
            command.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    try:
        if args.action == "snapshot":
            snapshot(args.source, args.target, args.version, args.seed)
        else:
            restore(args.source, args.target)
    except (OSError, ValueError, KeyError, shutil.Error) as error:
        parser.exit(1, f"Stopped: {error}\n")


if __name__ == "__main__":
    main()
