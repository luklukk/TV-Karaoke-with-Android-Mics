"""Run inside the CI container. No host audio devices or external clients."""

import hashlib
import http.client
import json
import os
from pathlib import Path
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
stream = request("/stream")
headers["X-Session"] = json.loads(stream.readline())["session"]
info = json.loads(stream.readline())
initial = json.loads(stream.readline())
assert initial["backend"] == "ALSA" and initial["live"] == 0
assert initial["burst"] == 128 and initial["buffer"] == 384
assert initial["xruns"] == 0 and initial["callbacks"] > 0
marker = Path("/state/test-marker")
if "restart" in sys.argv:
    marker.write_text(json.dumps([link, service["instance"], info["code"]]))
    request("/control", "t 9", 204)
    assert any(json.loads(stream.readline())["target"] == 9 for _ in range(20))
    headers["X-RoomMic-Instance"] = service["instance"]
    request("/service/restart", status=400)
    headers["X-RoomMic-Confirm"] = "restart"
    assert json.load(request("/service/restart"))["restarting"]
else:
    before, instance, code = json.loads(marker.read_text())
    assert link == before and instance != service["instance"] and code != info["code"]
    print("Docker TLS identity, ALSA stats, controls and muted restart passed")
