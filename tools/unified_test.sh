#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export XDG_RUNTIME_DIR=/run/user/$(id -u)
export DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus
# Upgrade a configured installation in the disposable Ubuntu CI VM.
sudo apt-get install -y --no-install-recommends dbus-user-session ./build/roommic-lan_*_amd64.deb
sudo loginctl enable-linger "$USER"
sudo systemctl start user@$(id -u).service
sudo ip addr add 192.168.88.221/32 dev lo
mkdir -p ~/.config/roommic-lan
echo 'ROOMMIC_OPTIONS="--bind 192.168.88.221 --no-mdns"' > ~/.config/roommic-lan/environment
systemctl --user daemon-reload
systemctl --user start pipewire.service wireplumber.service
pw-cli create-node adapter '{ factory.name=support.null-audio-sink node.name=roommic-test media.class=Audio/Sink object.linger=true audio.position=[ FL FR ] }'
roommic-service enable > /dev/null
before=$(roommic-service link)
systemctl --user stop roommic-lan
sudo apt-get install -y --no-install-recommends ./build/roommic_*.deb
systemctl --user daemon-reload
systemctl --user is-enabled roommic-lan
systemctl --user start roommic-lan
# The room code changes with each room. The address and certificate do not.
after=$(roommic service link)
test "${after%#*}" = "${before%#*}"
roommic service status
python3 tools/unified_update_test.py
xvfb-run -a -s "-screen 0 1280x900x24" python3 tools/unified_test.py
# The last test is still the boss of that room. Open a new one.
roommic service rotate > /dev/null
python3 tools/lan_restart_test.py
roommic service disable
