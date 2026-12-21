"""Shared HTTPS mixer tests with simulated phones. Listen only on loopback."""

import hashlib
import http.client
import json
from pathlib import Path
import ssl
import sys
from unittest.mock import patch
import threading
import time

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "linux"))
from lan import LanMixer, private, tls_context

assert all(map(private, ["192.168.1.3", "10.0.1.4", "172.31.4.5"]))
assert not any(
    map(private, ["127.0.0.1", "0.0.0.0", "172.32.0.1", "169.254.0.1", "203.0.113.1"])
)
host = "127.0.0.1"
context, fingerprint = tls_context(host)
server = LanMixer(host, 0, [str(root / ".tools/panel-fixture")], context)
threading.Thread(target=server.serve_forever, daemon=True).start()


def send(path, body="", session="", status=200, **override):
    # Pin the in-memory test server fingerprint before sending any credentials.
    conn = http.client.HTTPSConnection(
        *server.server_address, timeout=4, context=ssl._create_unverified_context()
    )
    conn.connect()
    assert (
        hashlib.sha256(conn.sock.getpeercert(True)).hexdigest().upper() == fingerprint
    )
    conn.request(
        "POST",
        path,
        body,
        headers={
            "Origin": server.origin,
            "X-RoomMic": server.key,
            "X-Session": session,
            **override,
        },
    )
    res = conn.getresponse()
    assert res.status == status, res.status
    if status != 200:
        res.close()
    return res


def until(stream, **expected):
    for _ in range(60):
        row = json.loads(stream.readline())
        if expected.items() <= row.items():
            return row
    raise AssertionError(expected)


try:
    room = server.start_room()
    send("/service/status", status=403, **{"X-RoomMic": "bad"})
    info = json.loads(send("/service/status").read())
    assert not info["managed"]
    instance = {"X-RoomMic-Instance": info["instance"]}
    send("/service/restart", status=404, **instance)
    send("/service/check", status=409)
    with patch("manage.latest", side_effect=OSError("offline")):
        send("/service/check", status=502, **instance)
    with patch("manage.latest", return_value="80.0.0") as latest:
        for _ in range(2):
            result = json.loads(send("/service/check", **instance).read())
            assert result == {"available": True, "latest": "80.0.0"}
        assert latest.call_count == 1
    server.next_check = 0
    with patch("manage.latest", return_value=info["version"]):
        assert not json.loads(send("/service/check", **instance).read())["available"]
    assert server.room is room and not room.ended
    send("/stream", status=403, **{"X-RoomMic": "bad"})
    send("/stream", status=403, Origin="https://example.invalid")
    send("/stream", status=403, Host="example.invalid")
    send("/control", "u", status=409)
    with send("/stream") as a, send("/stream") as b:
        first = until(a)["session"]
        second = until(b)["session"]
        assert first != second
        assert until(a)["code"] == until(b)["code"]
        until(a, live=0)
        send("/control", "u", first, 204)
        until(b, live=1)
        a.close()
        time.sleep(0.4)
        send("/control", "m", first, 409)
        send("/control", "t 10", second, 204)
        until(b, live=1, target=10)
    time.sleep(0.5)
    assert not room.clients
    assert not json.loads(room.latest)["live"]
    with send("/stream") as c:
        third = until(c)["session"]
        until(c, live=0, target=10)
        assert server.room is room
        send("/control", "q", third, 204)
        c.read()
    with send("/stream") as d:
        until(d, live=0, target=12)
        assert server.room is not room
        send("/control", "u", third, 409)
    print("Shared LAN HTTPS tests passed")
finally:
    server.shutdown()
    server.stop()
    server.server_close()
