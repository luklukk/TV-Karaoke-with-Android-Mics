"""Check a parent Compose project with inline settings and no dotenv file."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    parent = Path(tmp)
    checkout = parent / "roommic/TV-Karaoke-with-Android-Mics"
    folder = checkout / "linux/docker"
    folder.mkdir(parents=True)
    shutil.copy(root / "linux/docker/compose.base.yaml", folder)
    (parent / "compose.yaml").write_text("""services:
  roommic:
    extends:
      file: roommic/TV-Karaoke-with-Android-Mics/linux/docker/compose.base.yaml
      service: receiver
    container_name: roommic-receiver
    environment:
      ROOMMIC_IP: "192.168.88.1"
    ports:
      - "192.168.88.1:8443:8443/tcp"
      - "192.168.88.1:41747:41747/udp"
      - "192.168.88.1:41748:41748/udp"
    volumes:
      - "${DATA_PATH}/roommic/config:/etc/roommic/config"
      - "${DATA_PATH}/roommic/data:/etc/roommic/data"
""")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ROOMMIC_", "COMPOSE_"))}
    env["DATA_PATH"] = "/srv"
    model = json.loads(subprocess.check_output(
        ["docker", "compose", "config", "--format", "json"], cwd=parent, env=env
    ))
    assert list(model["services"]) == ["roommic"]
    service = model["services"]["roommic"]
    assert Path(service["build"]["context"]).resolve() == checkout.resolve(), service["build"]
    assert service["build"]["dockerfile"] == "linux/docker/Dockerfile"
    assert service["environment"]["ROOMMIC_IP"] == "192.168.88.1"
    assert service["environment"]["ROOMMIC_AUDIO"] == "pipewire"
    assert service["environment"]["ROOMMIC_HTTPS_PORT"] == "8443"
    assert service["restart"] == "unless-stopped" and service["read_only"]
    assert service.get("network_mode") != "host" and len(service["ports"]) == 3
    mounts = {v["target"]: v["source"] for v in service["volumes"]}
    assert mounts == {
        "/etc/roommic/config": "/srv/roommic/config",
        "/etc/roommic/data": "/srv/roommic/data",
        "/run/roommic/pipewire-0": "/run/user/1000/pipewire-0",
    }, mounts
    print("Parent project inherits receiver with inline LAN address, ports and bind mounts")
