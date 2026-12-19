#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
unit=ai-agents-mint.service
server="$HOME/minecraft/servers/vanilla-1.21.1"
dest="$HOME/.config/systemd/user/$unit"
[[ "$PWD" == "$HOME/ai_agents" && -x "$server/start.sh" && -f "$server/server.jar" ]] ||
    { echo "Check Mint repository and 1.21.1 launcher paths"; exit 1; }
# Upgrade only the original unmodified direct-launch service.
original=daa51b6c136a999aae18f7692036f43fccfa6af9082c9693c72f671189ddfe71
if [[ -L "$dest" || ( -e "$dest" && ! -f "$dest" ) ]]; then
    echo "Expected a regular service file. Left it unchanged."
    exit 1
fi
if [[ -f "$dest" ]] && ! cmp -s "systemd/$unit" "$dest" &&
    [[ "$(sha256sum < "$dest" | cut -d ' ' -f 1)" != "$original" ]]; then
    echo "Existing unit differs. Left it unchanged."
    exit 1
fi
/usr/bin/python3 src/minecraft_interface/mint_server.py --preflight
systemd-analyze --user verify "$PWD/systemd/$unit"
mkdir -p "$(dirname "$dest")"
if ! cmp -s "systemd/$unit" "$dest"; then
    install -m 0644 "systemd/$unit" "$dest"
fi
systemctl --user daemon-reload
echo "Installed $unit. No server started."
