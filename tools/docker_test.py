"""Run inside the CI container. No host audio devices or external clients."""

import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import ssl
import sys
from urllib.parse import urlsplit

assert os.geteuid() != 0
link = Path("/state/.local/state/roommic-lan/link").read_text()
fingerprint, address = link.splitlines()
url = urlsplit(address)
headers = {"Origin": "https://" + url.netloc, "X-RoomMic": url.fragment}


def request(path, body="", status=200):
    conn = http.client.HTTPSConnection(
        url.hostname, url.port, timeout=4, context=ssl._create_unverified_context()
    )
    conn.connect()
    assert (
        hashlib.sha256(conn.sock.getpeercert(True)).hexdigest().upper()
        == fingerprint.split()[-1]
    )
    conn.request("POST", path, body, headers)
    response = conn.getresponse()
    assert response.status == status, response.status
    return response


service = json.load(request("/service/status"))
assert service["managed"] and service["channel"] == "docker"
assert service["onDemand"]
if "restart" not in sys.argv:
    assert not service["active"]
    request("/stream", status=409)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as idle:
        idle.bind(("0.0.0.0", 41747))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as idle:
        idle.bind(("0.0.0.0", 41748))
headers["X-RoomMic-Start"] = "1"
stream = request("/stream")
del headers["X-RoomMic-Start"]
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
    probe.settimeout(1.5)
    probe.sendto(b"ROOMMIC?", (url.hostname, 41747))
    reply, _ = probe.recvfrom(64)
    assert reply == f"ROOMMIC!41748 {url.hostname}".encode(), reply
headers["X-Session"] = json.loads(stream.readline())["session"]
info = json.loads(stream.readline())
# Starting the ALSA writer and emitting the first panel snapshot are
# asynchronous. Require actual playback within a bounded number of reports.
for _ in range(20):
    initial = json.loads(stream.readline())
    assert initial["live"] == 0 and initial["xruns"] == 0, initial
    if initial["callbacks"] > 0:
        break
else:
    raise AssertionError("ALSA writer did not start")
assert initial["backend"] == "ALSA" and initial["live"] == 0
assert initial["burst"] == 128 and initial["buffer"] == 384
assert initial["adaptive"] and initial["revision"] == 0
assert initial["requested"] == 128 and initial["periods"] == 3
marker = Path("/state/test-marker")
if "restart" in sys.argv:
    marker.write_text(json.dumps([link, service["instance"], info["code"]]))
    request("/control", "t 9", 204)
    assert any(json.loads(stream.readline())["target"] == 9 for _ in range(20))
    def read_until(**expected):
        for _ in range(30):
            state = json.loads(stream.readline())
            if expected.items() <= state.items():
                return state
        raise AssertionError(expected)

    for invalid in ("a 64 1", "a 128 5", "a 64 3 junk", "a 65 2", "j 2"):
        request("/control", invalid, 400)
    request("/control", "j 0", 204)
    read_until(adaptive=0)
    request("/control", "j 1", 204)
    read_until(adaptive=1)
    for revision, (period, count) in enumerate(
        [(96, 3), (64, 3), (64, 2), (256, 4), (128, 3)], 1
    ):
        request("/control", "u", 204)
        before = read_until(live=1)
        request("/control", f"a {period} {count}", 204)
        after = read_until(revision=revision, requested=period, periods=count, live=0)
        assert after["burst"] == period and after["buffer"] == period * count
        assert after["target"] == 9 and not after["restored"]
        assert after["callbacks"] > before["callbacks"]
    print("Five live ALSA buffer changes, auto-mute and adaptive controls passed")
    headers["X-RoomMic-Instance"] = service["instance"]
    request("/service/restart", status=400)
    headers["X-RoomMic-Confirm"] = "restart"
    assert json.load(request("/service/restart"))["restarting"]
else:
    before, instance, code = json.loads(marker.read_text())
    assert link == before and instance != service["instance"] and code != info["code"]
    print("Docker TLS identity, ALSA stats, controls and muted restart passed")
    request("/control", "q", 204)
    assert stream.read() is not None
    assert not json.load(request("/service/status"))["active"]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as idle:
        idle.bind(("0.0.0.0", 41748))
    print("No UDP audio listener before Start room or after End room")
