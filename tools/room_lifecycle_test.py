"""Exercise the desktop app's room lifetime on loopback without an audio device."""

import http.client
import json
from pathlib import Path
import ssl
import sys
import threading
import time

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "linux"))
from lan import LanMixer, tls_context

context, _ = tls_context("127.0.0.1")
server = LanMixer("127.0.0.1", 0, ["/usr/bin/false"], context, on_demand=True)
server.idle_grace = 0.7
threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()


def request(path, status=200, command="", session="", start=False, key=None):
    conn = http.client.HTTPSConnection(
        *server.server_address, timeout=3, context=ssl._create_unverified_context()
    )
    headers = {
        "Origin": server.origin,
        "X-RoomMic": key or boss,
        "X-Session": session,
    }
    if start:
        headers["X-RoomMic-Start"] = "1"
    conn.request("POST", path, command, headers)
    res = conn.getresponse()
    assert res.status == status, res.status
    if path != "/stream" or status != 200:
        res.read()
        res.close()
    return res


def wait_for(test):
    for _ in range(100):
        if test():
            return
        time.sleep(0.03)
    raise AssertionError("Timed out waiting for room state")


def connect(explicit):
    stream = request("/stream", start=explicit)
    session = json.loads(stream.readline())["session"]
    stream.readline()
    return stream, session


boss = server.roles.join()
try:
    request("/service/status")
    request("/stream", 409)
    request("/stream", 403, start=True, key="invalid")
    assert server.room is None and server.discovery is None
    request("/stream", 503, start=True)
    wait_for(lambda: server.room is None and server.discovery is None)
    server.command = [str(root / ".tools/panel-fixture")]
    first, one = connect(True)
    room = server.room
    assert server.discovery and not room.ended
    second, two = connect(False)
    first.close()
    wait_for(lambda: room.clients == {two})
    request("/control", 204, "u", two)
    wait_for(lambda: json.loads(room.latest)["live"])
    second.close()
    wait_for(lambda: not room.clients and not json.loads(room.latest)["live"])
    third, three = connect(False)
    time.sleep(server.idle_grace + 0.1)
    assert server.room is room and not room.ended
    third.close()
    wait_for(lambda: server.room is None and server.discovery is None)
    assert room.process.poll() == 0
    fourth, four = connect(True)
    request("/control", 409, "u", three)
    request("/control", 204, "q", four)
    wait_for(lambda: server.room is None and server.discovery is None)
    fourth.close()
    # Ending and reopening a room kept the boss. A room opened by the window has none.
    assert server.roles.is_boss(boss)
    server.start_room()
    request("/service/status", 403)
    print(
        "Idle, failed start, host reconnect, last-tab cleanup and explicit end passed"
    )
finally:
    server.shutdown()
    server.stop()
    server.server_close()
