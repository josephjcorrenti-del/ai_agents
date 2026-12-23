"""Install an explicitly authorized user service; never start or overwrite it."""
import argparse
from pathlib import Path
import subprocess
from minecraft_interface.configuration import arguments, from_args, ROOT
from minecraft_interface.server_manager import preflight, unit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    arguments(parser)
    config = from_args(parser.parse_args())
    if not config.managed:
        parser.error('Startup not authorized')
    preflight(config.folder, config)
    if not (config.folder / 'server.jar').is_file() or not (config.folder / 'start.sh').is_file():
        parser.error('Missing server launcher')
    import sys
    def quote(value):
        value = str(value)
        if any(c in value for c in '\n\r"\\%$'):
            raise ValueError('Unsupported service path')
        return '"' + value + '"'
    args = ' '.join(map(quote, ['--config-dir', config.directory, '--experiment', config.experiment, '--player', config.player]))
    python = quote(sys.executable)
    content = f'''[Unit]
Description=AI Agents configured Minecraft server
[Service]
Type=exec
WorkingDirectory={ROOT}
ExecStartPre={python} -m minecraft_interface.server_manager {args}
ExecStart={python} {quote(ROOT / 'scripts/server_console.py')} {args}
KillMode=mixed
Restart=no
TimeoutStopSec=120
UMask=0077
'''
    dest = Path.home() / '.config/systemd/user' / unit(config)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink() or (dest.exists() and dest.read_text() != content):
        parser.error('Existing unit differs; left unchanged')
    created = False
    try:
        if not dest.exists():
            with dest.open('x') as stream:
                created = True
                stream.write(content)
        subprocess.run(['systemd-analyze', '--user', 'verify', str(dest)], check=True)
        subprocess.run(['systemctl', '--user', 'daemon-reload'], check=True)
    except Exception:
        if created:
            dest.unlink(missing_ok=True)
        raise

if __name__ == '__main__':
    main()
