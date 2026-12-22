"""Restart the actual packaged RoomMic user service on the disposable CI runner."""

import hashlib
import http.client
import json
import ssl
import subprocess
import time
from urllib.parse import urlsplit

from join import join


def run(*args):
    return subprocess.check_output(args, text=True, timeout=10).strip()


def pid():
    return run("systemctl", "--user", "show", "roommic-lan", "-p", "MainPID", "--value")


link = run("roommic-service", "link")
url = urlsplit(link.split()[-1])
headers = {"Origin": "https://" + url.netloc, "X-RoomMic": join(link.split()[-1])["token"]}


def post(path, status=200, **extra):
    client = http.client.HTTPSConnection(
        url.hostname, url.port, timeout=4, context=ssl._create_unverified_context()
    )
    client.connect()
    assert (
        hashlib.sha256(client.sock.getpeercert(True)).hexdigest().upper()
        == link.split()[-2]
    )
    client.request("POST", path, "", headers={**headers, **extra})
    response = client.getresponse()
    assert response.status == status, (path, response.status)
    if path == "/stream":
        return response
    body = response.read()
    return json.loads(body) if status == 200 else None


before = pid()
info = post("/service/status")
assert info["managed"]
headers["X-RoomMic-Instance"] = info["instance"]
post("/service/restart", 403, **{"X-RoomMic": "invalid"})
post("/service/restart", 400)
post("/service/restart", 409, **{"X-RoomMic-Instance": "stale"})
assert pid() == before
with post("/stream") as stream:
    stream.readline()
    code = json.loads(stream.readline())["code"]
    post("/service/restart", **{"X-RoomMic-Confirm": "restart"})
    assert any(json.loads(stream.readline()).get("restarting") for _ in range(30))
deadline = time.monotonic() + 32
while time.monotonic() < deadline:
    time.sleep(0.5)
    try:
        new = post("/service/status")
        if new["instance"] != info["instance"]:
            break
    except (OSError, http.client.HTTPException):
        pass
else:
    raise AssertionError("Service did not return after restart")
assert pid() != before
renewed = run("roommic-service", "link")
assert renewed.split("#")[0] == link.split("#")[0] and renewed != link
post("/service/restart", 409, **{"X-RoomMic-Confirm": "restart"})
with post("/stream") as stream:
    stream.readline()
    assert json.loads(stream.readline())["code"] != code
    assert not json.loads(stream.readline())["live"]
print(
    "Authorized web restart changed service PID and phone code, kept the boss and address, rejected replay, returned muted."
)
