"""Exercise the loopback server with the native fixture, no GUI or audio devices."""
import http.client
import json
from pathlib import Path
import sys
import threading
import time

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "linux"))
from web import Mixer

server = Mixer(0, [str(root / ".tools/panel-fixture")])
threading.Thread(target=server.serve_forever, daemon=True).start()
headers = {"Origin": server.origin, "X-RoomMic": server.key}


def request(path, body="", expected=200, **override):
    conn = http.client.HTTPConnection(*server.server_address, timeout=3)
    conn.request("POST", path, body, headers={**headers, **override})
    response = conn.getresponse()
    assert response.status == expected, response.status
    if expected != 200:
        response.close()
    return response


def snapshot(stream, **fields):
    for _ in range(30):
        data = json.loads(stream.readline())
        if fields.items() <= data.items():
            return data
    raise AssertionError(fields)


def wait_stop():
    for _ in range(100):
        if server.child is None:
            return
        time.sleep(0.03)
    raise AssertionError("Child stayed alive")


try:
    request("/stream", expected=403, Origin="http://example.invalid")
    request("/stream", expected=403, Host="example.invalid")
    request("/stream", expected=403, **{"X-RoomMic": "wrong"})
    with request("/stream") as stream:
        headers["X-Session"] = snapshot(stream)["session"]
        assert snapshot(stream)["code"] == "K7P-4M9"
        assert len(snapshot(stream, live=0)["channels"]) == 4
        request("/stream", expected=409)
        request("/control", "m\nu", 400)
        request("/control", "c 2 151", 400)
        request("/control", "u", 409, **{"X-Session": "stale"})
        request("/control", "u", 204)
        snapshot(stream, live=1)
        request("/control", "m", 204)
        snapshot(stream, live=0)
        request("/control", "t 7", 204)
        snapshot(stream, target=7)
        request("/control", "q", 204)
        stream.read()
    wait_stop()
    with request("/stream") as stream:
        assert snapshot(stream)["session"] != headers["X-Session"]
        request("/control", "u", 409)
        snapshot(stream, live=0)
    wait_stop()
    print("Loopback web mixer tests passed")
finally:
    server.shutdown()
    server.stop()
    server.server_close()
