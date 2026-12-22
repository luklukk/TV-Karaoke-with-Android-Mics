"""Shared HTTPS mixer tests with simulated phones. Listen only on loopback."""

import base64
import hashlib
import http.client
import json
from pathlib import Path
import socket
import ssl
import struct
import sys
from unittest.mock import patch
import threading
import tempfile
import time

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "linux"))
from lan import LanMixer, private, tls_context
import daemon_state
from join import join
from roles import HOLD, Roles

with tempfile.TemporaryDirectory() as tmp, patch.object(daemon_state, "STATE", Path(tmp)):
    saved = "a" * 32
    (Path(tmp) / "boss").write_text(saved)
    assert daemon_state.restored_boss() == saved
    assert daemon_state.restored_boss() is None
    (Path(tmp) / "boss").write_text("  ")
    assert daemon_state.restored_boss() is None

with patch("roles.time.monotonic", return_value=0) as clock:
    roles = Roles()
    boss, second, third = roles.join(), roles.join(), roles.join()
    assert roles.is_boss(boss) and not roles.is_boss(second)
    assert not roles.is_boss("") and not roles.is_boss(None)
    roles.connect(boss, "mic")
    roles.connect(third, "mic")
    roles.disconnect(boss, "mic")
    clock.return_value = HOLD - 1
    roles.tick()
    assert roles.is_boss(boss), "Boss lost the role while briefly away"
    assert roles.join(boss) == boss
    clock.return_value = HOLD
    roles.tick()
    assert roles.is_boss(third), "Role should pass to a connected singer"
    assert roles.join(boss) != boss, "An absent guest's token should expire"
    roles.disconnect(third, "mic")
    clock.return_value = HOLD * 3
    roles.tick()
    assert roles.is_boss(third), "Keep the role when nobody is there to take it"
    roles.connect(roles.join("chosen by the client"), "mic")
    roles.tick()
    assert not roles.is_boss(third) and not roles.is_boss("chosen by the client")
    roles.reset()
    assert not roles.is_boss(third)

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
            "X-RoomMic": boss,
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
    link = server.origin + "/mic"
    boss = ""
    join(link, "K7P-4M9", status=409)
    send("/service/status", status=403)
    room = server.start_room()
    with room.changed:
        assert room.changed.wait_for(lambda: room.info, 5)
    assert server.join_link() == link + "#K7P-4M9"
    join(link, "WRONG1", status=403)
    first_guest = join(link, "k7p4m9")
    assert first_guest["boss"]
    boss = first_guest["token"]
    guest = join(link, "K7P-4M9")
    assert not guest["boss"] and guest["token"] != boss
    assert join(link, "K7P-4M9", boss) == first_guest
    for path in ("/service/status", "/stream", "/control"):
        send(path, status=403, **{"X-RoomMic": guest["token"]})
    send("/service/status", status=403, **{"X-RoomMic": "bad"})
    info = json.loads(send("/service/status").read())
    assert not info["managed"]
    instance = {"X-RoomMic-Instance": info["instance"]}
    send("/service/restart", status=404, **instance)
    send("/service/check", status=409)
    with patch("manage.newest", side_effect=OSError("offline")):
        send("/service/check", status=502, **instance)
    with patch("manage.newest", return_value="80.0.0") as newest:
        for _ in range(2):
            result = json.loads(send("/service/check", **instance).read())
            assert result == {"available": True, "latest": "80.0.0"}
        assert newest.call_count == 1
    server.next_check = 0
    with patch("manage.newest", return_value=info["version"]):
        assert not json.loads(send("/service/check", **instance).read())["available"]
    # The background service must never be offered an unsigned pre-release.
    server.next_check = 0
    with patch.object(LanMixer, "managed", True), patch("manage.latest", return_value="80.0.0"), patch(
        "manage.newest", side_effect=AssertionError
    ):
        assert json.loads(send("/service/check", **instance).read())["latest"] == "80.0.0"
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
    # Verify built-in UDP LAN discovery responder (ignores bad payloads, replies with audio port + IP)
    assert server.discovery and server.discovery.port > 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.settimeout(0.4)
        probe.sendto(b"BAD?", ("127.0.0.1", server.discovery.port))
        try:
            probe.recvfrom(64)
            raise AssertionError("Unexpected reply to invalid discovery payload")
        except socket.timeout:
            pass
        probe.sendto(b"ROOMMIC?", ("127.0.0.1", server.discovery.port))
        reply, _ = probe.recvfrom(64)
        assert reply == b"ROOMMIC!41748 127.0.0.1", reply

    # Verify browser mic static routes + WebSocket auth/RTT/audio bridge
    for asset in ("/mic", "/mic.js", "/mic-art.js", "/mic-themes.json", "/mic.css", "/mic-worklet.js", "/qr.js"):
        conn = http.client.HTTPSConnection(
            *server.server_address, timeout=4, context=ssl._create_unverified_context()
        )
        conn.request("GET", asset, headers={"Host": server.authority})
        res = conn.getresponse()
        assert res.status == 200 and len(res.read()) > 100, (asset, res.status)
        conn.close()

    def ws_connect(origin=None):
        raw = socket.create_connection(server.server_address, timeout=4)
        tls = ssl._create_unverified_context().wrap_socket(raw)
        key_hdr = base64.b64encode(b"0123456789abcdef").decode()
        req = (
            "GET /mic-ws HTTP/1.1\r\n"
            f"Host: {server.authority}\r\n"
            f"Origin: {origin or server.origin}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key_hdr}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode()
        tls.sendall(req)
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = tls.recv(1024)
            if not chunk:
                break
            head += chunk
        return tls, head

    def ws_client_send(tls, opcode, payload):
        mask = b"\x37\xfa\x21\x3d"
        n = len(payload)
        if n < 126:
            hdr = bytes([0x80 | opcode, 0x80 | n])
        else:
            hdr = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, n)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        tls.sendall(hdr + mask + masked)

    def ws_client_recv(tls):
        hdr = tls.recv(2)
        op = hdr[0] & 0x0F
        ln = hdr[1] & 0x7F
        if ln == 126:
            ln = struct.unpack("!H", tls.recv(2))[0]
        data = b""
        while len(data) < ln:
            data += tls.recv(ln - len(data))
        return op, data

    # Reject cross-origin WebSocket upgrade
    bad_tls, bad_head = ws_connect(origin="https://evil.invalid")
    assert b"403" in bad_head, bad_head
    bad_tls.close()

    for invalid in [{"code": "WRONG1"}, [], {"code": "ñ12345"}]:
        w1, h1 = ws_connect()
        assert b"101 Switching Protocols" in h1, h1
        ws_client_send(w1, 0x1, json.dumps(invalid).encode())
        op, body = ws_client_recv(w1)
        assert op == 0x1 and json.loads(body)["ok"] is False
        w1.close()

    # Accept real room code ("K7P-4M9" from panel fixture), echo RTT ping, forward PCM16
    w2, h2 = ws_connect()
    assert b"101 Switching Protocols" in h2, h2
    ws_client_send(w2, 0x1, json.dumps({"code": "k7p 4m9"}).encode())
    op, body = ws_client_recv(w2)
    assert op == 0x1 and json.loads(body).items() >= {"ok": True, "frames": 96, "boss": False}.items()
    guest = json.loads(body)["token"]
    ping = struct.pack("<d", 1234.5)
    ws_client_send(w2, 0x2, ping)
    op, pong = ws_client_recv(w2)
    assert op == 0x2 and pong == ping
    # A singer hears about it when the role reaches their phone.
    server.roles.boss = guest
    ws_client_send(w2, 0x2, ping)
    # The server may notice the change before or after it echoes the ping.
    assert sorted(ws_client_recv(w2) for _ in range(2)) == [(0x1, b'{"boss": true}'), (0x2, ping)]
    send("/service/status", status=403)
    send("/service/status", **{"X-RoomMic": guest})
    ws_client_send(w2, 0x2, b"\x00\x10" * 96)
    ws_client_send(w2, 0x8, b"")
    w2.close()
    # Guessing is slowed down, even with the right code at the end.
    server.misses.clear()
    for _ in range(10):
        join(link, "WRONG1", status=403)
    join(link, "K7P-4M9", status=429)
    print("Shared LAN HTTPS tests passed")
finally:
    server.shutdown()
    server.stop()
    server.server_close()
