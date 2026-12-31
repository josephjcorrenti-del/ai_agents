"""Install a user service that keeps one agent in the world; never start or overwrite it."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from minecraft_interface.configuration import arguments, from_args, ROOT


def unit(config):
    return f"ai-agents-{config.experiment}-{config.player}-agent.service"


def quote(value):
    value = str(value)
    if any(c in value for c in '\n\r"\\%$'):
        raise ValueError('Unsupported service path')
    return '"' + value + '"'


def content(config, python, node):
    args = ' '.join(map(quote, ['--config-dir', config.directory, '--experiment', config.experiment, '--player', config.player]))
    return f'''[Unit]
Description=AI Agents {config.player} in {config.experiment}
[Service]
Type=exec
WorkingDirectory={ROOT}
Environment={quote(f'PATH={Path(node).parent}:/usr/local/bin:/usr/bin:/bin')}
Environment=PYTHONUNBUFFERED=1
ExecStart={quote(python)} -m minecraft_interface.player serve {args}
KillMode=mixed
Restart=no
TimeoutStopSec=60
UMask=0077
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    arguments(parser)
    config = from_args(parser.parse_args())
    if not config.trial or not config.commander:
        parser.error('Nobody is authorized to give this agent orders')
    if not (node := shutil.which('node')):
        parser.error('Node.js was not found')
    text, dest = content(config, sys.executable, node), Path.home() / '.config/systemd/user' / unit(config)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink() or (dest.exists() and dest.read_text() != text):
        parser.error('Existing unit differs; left unchanged')
    created = False
    try:
        if not dest.exists():
            with dest.open('x') as stream:
                created = True
                stream.write(text)
        subprocess.run(['systemd-analyze', '--user', 'verify', str(dest)], check=True)
        subprocess.run(['systemctl', '--user', 'daemon-reload'], check=True)
    except Exception:
        if created:
            dest.unlink(missing_ok=True)
        raise
    print(f'Installed {unit(config)}. It is not running yet.')


if __name__ == '__main__':
    main()
