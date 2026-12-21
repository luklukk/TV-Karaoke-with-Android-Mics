"""Send generated RoomMic PCM to the disposable CI receiver over its bridge."""

import hashlib
import http.client
import json
import os
import socket
import ssl
import struct
import sys
from urllib.parse import urlsplit
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

cert, link = sys.stdin.read().splitlines()
url = urlsplit(link)
conn = http.client.HTTPSConnection(
    url.hostname, url.port, timeout=5, context=ssl._create_unverified_context()
)
conn.connect()
assert (
    hashlib.sha256(conn.sock.getpeercert(True)).hexdigest().upper() == cert.split()[-1]
)
conn.request(
    "POST",
    "/stream",
    "",
    {"X-RoomMic": url.fragment, "Origin": "https://" + url.netloc, "X-RoomMic-Start": "1"},
)
stream = conn.getresponse()
assert stream.status == 200
stream.readline()
code = json.loads(stream.readline())["code"].replace("-", "")
cipher = AESGCM(hashlib.pbkdf2_hmac("sha256", code.encode(), b"roommic-v1", 10000, 16))
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
    udp.settimeout(2)
    udp.connect((url.hostname, 41748))
    for i in range(2):
        header = os.urandom(8) + struct.pack(">IQ", 0, 0)
        pcm = struct.pack("<240h", *([512, -512] * 120))
        packet = header + cipher.encrypt(header[:12], pcm, header)
        udp.send(packet)
        assert udp.recv(32) == packet[-16:]
for _ in range(12):
    data = json.loads(stream.readline())
    assert data["live"] == 0
    if sum(c["active"] for c in data["channels"]) == 2:
        break
else:
    raise AssertionError("Expected two active encrypted senders")
print("Two synthetic senders acknowledged and visible on the muted mixer")
