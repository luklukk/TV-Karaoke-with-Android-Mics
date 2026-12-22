"""Verify two distinct frequencies at the monitor of the host's shared output."""

import array
import hashlib
import http.client
import json
import math
import os
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

cert, link = sys.stdin.read().splitlines()
url = urlsplit(link)
assert url.hostname == os.environ["ROOMMIC_IP"]
assert url.scheme == "https" and url.port == 8443
assert url.netloc == f"{url.hostname}:8443"
headers = {"Origin": "https://" + url.netloc, "X-RoomMic": url.fragment}


def post(path, body="", status=200):
    conn = http.client.HTTPSConnection(
        url.hostname, url.port, timeout=6, context=ssl._create_unverified_context()
    )
    conn.connect()
    assert (
        hashlib.sha256(conn.sock.getpeercert(True)).hexdigest().upper()
        == cert.split()[-1]
    )
    conn.request("POST", path, body, headers)
    response = conn.getresponse()
    assert response.status == status, response.status
    return response


def tone(frequency, count):
    return array.array(
        "h",
        (
            int(5500 * math.sin(2 * math.pi * frequency * i / 48000))
            for i in range(count)
        ),
    ).tobytes()


def amplitude(data, hz):
    step = 2 * math.pi * hz / 48000
    # Average magnitudes of short windows to tolerate clock correction and XRUNs.
    levels = []
    for start in range(0, len(data) - 959, 960):
        block = data[start : start + 960]
        levels.append(
            math.hypot(
                sum(x * math.sin(step * i) for i, x in enumerate(block)),
                sum(x * math.cos(step * i) for i, x in enumerate(block)),
            )
            / 480
        )
    return sum(levels) / len(levels)


status = json.load(post("/service/status"))
assert status["backend"] == "pipewire" and not status["active"]
headers["X-RoomMic-Instance"] = status["instance"]
outputs = json.load(post("/service/audio"))
assert any(s["name"] == "roommic_test" for s in outputs["outputs"]), outputs
headers["X-RoomMic-Start"] = "1"
stream = post("/stream")
headers.pop("X-RoomMic-Start")
headers["X-Session"] = json.loads(stream.readline())["session"]
room = json.loads(stream.readline())
assert room["ip"] == url.hostname
code = room["code"].replace("-", "")
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as discovery:
    discovery.settimeout(3)
    discovery.connect((url.hostname, 41747))
    discovery.send(b"ROOMMIC?")
    assert discovery.recv(128) == f"ROOMMIC!41748 {url.hostname}".encode()
cipher = AESGCM(hashlib.pbkdf2_hmac("sha256", code.encode(), b"roommic-v1", 10000, 16))
initial = json.loads(stream.readline())
assert initial["target"] == 10 and initial["master"] == 21, initial
assert initial["backend"] == "PipeWire" and initial["adaptive"] and not initial["live"]
post("/control", "j 0", 204)
assert any(not json.loads(stream.readline())["adaptive"] for _ in range(25))
post("/control", "j 1", 204)
with tempfile.TemporaryDirectory() as tmp, socket.socket(
    socket.AF_INET, socket.SOCK_DGRAM
) as udp:
    udp.connect((url.hostname, 41748))
    source = os.urandom(8)
    pcm = tone(1000, 240)
    raw = tmp + "/song.raw"
    with open(raw, "wb") as f:
        f.write(tone(400, 48000) * 15)
    fmt = [
        "--raw",
        "--rate=48000",
        "--channels=1",
        "--format=s16le",
        "--latency-msec=50",
    ]
    backing = subprocess.Popen(["paplay", *fmt, "--client-name=Backing test", raw])
    recording = open(tmp + "/mix.raw", "w+b")
    capture = subprocess.Popen(
        ["parec", *fmt, "--device=roommic_test.monitor"], stdout=recording
    )
    try:
        time.sleep(0.6)
        seq = 0
        for live in [True, False]:
            post("/control", "u" if live else "m", 204)
            start = os.fstat(recording.fileno()).st_size
            due = time.monotonic()
            for i in range(350):
                header = source + struct.pack(">IQ", seq, seq * 240)
                packet = header + cipher.encrypt(header[:12], pcm, header)
                udp.send(packet)
                if seq == 0:
                    udp.settimeout(2)
                    assert udp.recv(32) == packet[-16:]
                seq += 1
                due += 0.005
                time.sleep(max(0, due - time.monotonic()))
            routes = json.load(post("/service/audio"))
            print(routes, flush=True)
            assert any(
                s["name"] == "roommic_test"
                and "RoomMic" in s["clients"]
                and "Other playback" in s["clients"]
                for s in routes["outputs"]
            )
            assert capture.poll() is None and backing.poll() is None
            size = os.fstat(recording.fileno()).st_size
            assert size - start >= 96000, size - start
            data = array.array("h", os.pread(recording.fileno(), 96000, size - 96000))
            music, mic = amplitude(data, 400), amplitude(data, 1000)
            print(
                "live",
                live,
                "400 Hz backing",
                round(music),
                "1000 Hz vocal",
                round(mic),
                flush=True,
            )
            assert music > 500
            assert mic > 100 if live else mic < 50
        post("/control", "q", 204)
        assert backing.poll() is None
        print(
            "Verified two simultaneous signals at one PipeWire sink and independent RoomMic mute"
        )
    finally:
        for process in [backing, capture]:
            process.terminate()
            process.wait(timeout=3)
        recording.close()
