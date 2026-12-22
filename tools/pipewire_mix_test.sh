#!/usr/bin/env bash
# Run on a disposable Ubuntu CI host in a separate user bus and audio graph.
set -euo pipefail
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR="$(mktemp -d)"
export PULSE_SERVER="unix:$XDG_RUNTIME_DIR/pulse/native"
export ROOMMIC_SOCKET="$XDG_RUNTIME_DIR/pipewire-0"
export ROOMMIC_IP=192.168.88.1
compose() { docker compose -f linux/docker/compose.yaml "$@"; }
cleanup() {
    if [ "$?" -ne 0 ]; then
        cat "$XDG_RUNTIME_DIR"/{wp,pw,pulse}.log | tail -30
        compose exec -T receiver id || true
        compose exec -T receiver ls -ln /run/roommic || true
        compose exec -T receiver timeout 4 pw-cli ls Node || true
    fi
    linux/docker/roommic logs || true
    linux/docker/roommic down || true
    kill "${pulse:-}" "${wp:-}" "${pw:-}" 2>/dev/null || true
    sudo ip addr del "$ROOMMIC_IP/32" dev lo
}
sudo ip addr add "$ROOMMIC_IP/32" dev lo
trap cleanup EXIT
pipewire >"$XDG_RUNTIME_DIR/pw.log" 2>&1 & pw=$!
for i in {1..50}; do [ -S "$ROOMMIC_SOCKET" ] && break; sleep .1; done
wireplumber >"$XDG_RUNTIME_DIR/wp.log" 2>&1 & wp=$!
pipewire-pulse >"$XDG_RUNTIME_DIR/pulse.log" 2>&1 & pulse=$!
for i in {1..60}; do pactl info >/dev/null 2>&1 && break; sleep .15; done
pactl load-module module-null-sink sink_name=roommic_test rate=48000 channels=2
sleep 1
pactl set-default-sink roommic_test
# Simulate the previous named-volume receiver, including its exited init job.
sudo install -d -o "$(id -u)" -g "$(id -g)" -m 700 /etc/roommic/{config,data}
cat > "$XDG_RUNTIME_DIR/old.yaml" <<'OLD'
name: roommic
services:
  identity-init:
    image: roommic:local
    entrypoint: ["true"]
  receiver:
    image: roommic:local
    user: "0:0"
    network_mode: none
    volumes: ["identity:/state"]
    entrypoint: ["sleep", "120"]
volumes:
  identity:
OLD
legacy() { docker compose -f "$XDG_RUNTIME_DIR/old.yaml" "$@"; }
legacy up -d
legacy exec -T receiver sh -ec '
    mkdir -p /state/.local/state/roommic-lan
    cd /state/.local/state/roommic-lan
    python3 -c "import secrets; print(secrets.token_urlsafe(24))" > token
    openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=test -addext subjectAltName=IP:192.168.88.1 -keyout server.key -out server.pem 2>/dev/null
'
legacy exec -T receiver cat /state/.local/state/roommic-lan/token > "$XDG_RUNTIME_DIR/token"
linux/docker/roommic up --no-build >/dev/null
cmp "$XDG_RUNTIME_DIR/token" /etc/roommic/data/token
test "$(docker ps -a --filter label=com.docker.compose.project=roommic --format '{{.Names}}')" = roommic-receiver-1
python3 - <<'PYCONFIG'
import json
from pathlib import Path
config = Path("/etc/roommic/config/roommic.json")
assert json.loads(config.read_text()) == dict(bind="", sink="", quantum=128, target=12, master=25)
PYCONFIG
printf '%s\n' '{"target":10,"master":21}' > /etc/roommic/config/roommic.json
cp /etc/roommic/config/roommic.json "$XDG_RUNTIME_DIR/custom.json"
test "$(compose exec -T receiver id -u)" = "$(id -u)"
cp /etc/roommic/data/link "$XDG_RUNTIME_DIR/link"
linux/docker/roommic up --no-build >/dev/null
cmp "$XDG_RUNTIME_DIR/link" /etc/roommic/data/link
cmp "$XDG_RUNTIME_DIR/custom.json" /etc/roommic/config/roommic.json
docker inspect "$(compose ps -q receiver)" | python3 -c '
import json, os, sys
container = json.load(sys.stdin)[0]
network = container["NetworkSettings"]
assert container["Config"]["Entrypoint"][-2:] == ["--port", "8443"]
assert container["HostConfig"]["NetworkMode"] == "roommic_default"
assert network["Networks"]["roommic_default"]["IPAddress"] != os.environ["ROOMMIC_IP"]
ports = network["Ports"]
assert set(ports) == {"8443/tcp", "41748/udp", "41747/udp"}, ports
for name, bindings in ports.items():
    public_port = name.split("/")[0]
    assert bindings == [{"HostIp": os.environ["ROOMMIC_IP"], "HostPort": public_port}], bindings
print("Private Compose bridge and three LAN-only port mappings verified")
'
echo "Single unprivileged receiver, generated defaults, custom settings, identity migration and recreation passed"
test -z "$(compose exec -T receiver ls /dev | grep '^snd$' || true)"
linux/docker/roommic audio
linux/docker/roommic link | /usr/bin/python3 tools/pipewire_mix_test.py
