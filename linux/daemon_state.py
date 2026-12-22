"""Per-user identity, readiness and activity for the systemd receiver."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import time

STATE = (
    Path("/etc/roommic/data") if os.environ.get("ROOMMIC_DOCKER") == "1"
    else Path.home() / ".local/state/roommic-lan"
)


def save(path, contents):
    temp = path.with_name("." + path.name + ".new")
    temp.write_text(contents)
    temp.replace(path)


def initialize():
    os.umask(0o077)
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    STATE.chmod(0o700)


def identity():
    path = STATE / "token"
    if not path.exists():
        save(path, secrets.token_urlsafe(24))
    token = path.read_text().strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{32}", token):
        raise ValueError("Invalid saved host token. Restore it or move it aside and restart.")
    return token


def certificate(host):
    cert, key = STATE / "server.pem", STATE / "server.key"
    if cert.exists() and key.exists():
        # OpenSSL exits after -checkend, so check the IP separately.
        check = ["openssl", "x509", "-in", cert, "-noout"]
        expiry = subprocess.run(check + ["-checkend", "604800"], capture_output=True)
        ip = subprocess.run(check + ["-checkip", host], capture_output=True)
        if (
            expiry.returncode == 0
            and ip.returncode == 0
            and b"does match certificate" in ip.stdout
        ):
            return cert, key
    from lan import generate_certificate

    generate_certificate(host, cert, key, 365)
    return cert, key


@contextmanager
def gate(exclusive=False):
    # Keep a shared lock for each live browser. During activation, refuse new ones.
    with (STATE / "sessions.lock").open("a") as file:
        mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
        try:
            fcntl.flock(file, mode | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


class Monitor:
    def __init__(self, server, fingerprint):
        self.server = server
        self.last_seen = float("-inf")
        self.last_healthy = time.monotonic()
        self.idle = None
        self.next_check = 0
        server.key = identity()
        save(
            STATE / "link",
            f"Certificate SHA-256 {fingerprint}\n{server.origin}/#{server.key}\n",
        )
        self.tick()
        endpoint = os.environ.get("NOTIFY_SOCKET")
        if endpoint:
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
                sock.connect(
                    endpoint.replace("@", "\0", 1)
                    if endpoint.startswith("@")
                    else endpoint
                )
                sock.sendall(b"READY=1")

    def tick(self):
        room = self.server.room
        now = time.monotonic()
        if (room and room.ended and room.process.returncode != 0
                and not self.server.on_demand):
            raise OSError("Native receiver exited unexpectedly")
        if not room or room.ended:
            self.last_healthy = now
        if room and not room.ended and room.latest:
            data = json.loads(room.latest)
            if data["state"] not in ("error", "unconnected"):
                self.last_healthy = now
            elif now - self.last_healthy > 20:
                raise OSError("PipeWire output unavailable. Retrying the receiver.")
            if (
                room.clients
                or data["live"]
                or any(ch["active"] for ch in data["channels"])
            ):
                self.last_seen = now
        idle = now - self.last_seen > 60
        if self.idle != idle:
            save(STATE / "activity", "idle" if idle else "busy")
            self.idle = idle
        # The Docker host owns its LAN address. Only probe a native listener.
        if self.server.server_address[0] != "0.0.0.0" and now >= self.next_check:
            self.next_check = now + 30
            # A changed DHCP lease requires new bindings and a new IP certificate.
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.bind((self.server.server_address[0], 0))
