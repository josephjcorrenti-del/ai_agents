"""Copy legacy local settings into separate records without granting authority implicitly."""
import argparse
import json
import os
from pathlib import Path
from minecraft_interface.configuration import identifier, unique
from minecraft_interface.player import validate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy', type=Path)
    parser.add_argument('--config-dir', type=Path, default=Path('config'))
    for name in ('server', 'experiment', 'player'):
        parser.add_argument('--' + name, required=True, type=identifier)
    parser.add_argument('--server-directory', type=Path)
    parser.add_argument('--authorize-trial', action='store_true')
    parser.add_argument('--authorize-start', action='store_true')
    args = parser.parse_args()
    old = json.loads(args.legacy.read_text(), object_pairs_hook=unique)
    validate(old)
    identifier(old['world'])
    server = {k: old[k] for k in ('host', 'port', 'version')}
    if args.server_directory:
        server['directory'] = str(args.server_directory.expanduser().resolve())
    if args.authorize_start and not args.server_directory:
        parser.error('Startup requires server directory')
    exp = {k: old[k] for k in ('world', 'chunk_memory', 'excavation') if k in old}
    exp['server'] = args.server
    binding = {k: old[k] for k in ('host', 'port', 'version', 'world', 'username')}
    binding['server'] = args.server
    records = dict(servers={args.server: server}, experiments={args.experiment: exp},
                   players={args.player: {k: old[k] for k in ('username', 'auth_ui')}},
                   authorization={args.experiment: {args.player: dict(binding=binding,
                       trial=args.authorize_trial, start=args.authorize_start)}})
    os.umask(0o077)
    args.config_dir.mkdir(parents=True, exist_ok=True)
    paths = {args.config_dir / (name + '.json'): data for name, data in records.items()}
    if any(p.exists() or p.is_symlink() for p in paths):
        parser.error('Destination exists; no files changed')
    created = []
    try:
        for path, data in paths.items():
            with path.open('x') as stream:
                created.append(path)
                json.dump(data, stream, indent=2)
                stream.write('\n')
    except BaseException:
        for path in created:
            path.unlink()
        raise
    print('Migration complete; legacy file retained. Review authorization before connecting.')

if __name__ == '__main__':
    main()
