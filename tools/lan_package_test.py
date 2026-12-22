"""Start the actual portable build inside CI's isolated private IPv4 network."""

import hashlib
import http.client
import json
import os
import pty
from pathlib import Path
import signal
import ssl
import sys
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

from join import join

with tempfile.TemporaryDirectory() as folder:
    os.environ["XDG_RUNTIME_DIR"] = folder
    with subprocess.Popen(["pipewire"]) as pipewire:
        try:
            for _ in range(30):
                if (Path(folder) / "pipewire-0").exists():
                    break
                time.sleep(0.1)
            master, slave = pty.openpty()
            with subprocess.Popen(
                [
                    *(
                        [sys.argv[1], "lan"]
                        if len(sys.argv) > 1
                        else ["build/roommic-lan/roommic-lan"]
                    ),
                    "--no-mdns",
                ],
                stdin=slave,
                stdout=subprocess.PIPE,
                text=True,
            ) as cli:
                try:
                    assert "starts muted" in cli.stdout.readline()
                    fingerprint = cli.stdout.readline().split()[-1]
                    link = cli.stdout.readline().split()[-1]
                    url = urlsplit(link)
                    assert url.hostname == "192.168.88.1" and url.port == 41749

                    def connect():
                        conn = http.client.HTTPSConnection(
                            url.hostname,
                            url.port,
                            timeout=5,
                            source_address=("192.168.88.2", 0),
                            context=ssl._create_unverified_context(),
                        )
                        conn.connect()
                        assert (
                            hashlib.sha256(conn.sock.getpeercert(True))
                            .hexdigest()
                            .upper()
                            == fingerprint
                        )
                        return conn

                    for path in ["/", "/mixer.css", "/mixer.js", "/roommic.svg"]:
                        conn = connect()
                        conn.request("GET", path)
                        res = conn.getresponse()
                        assert res.status == 200 and len(res.read()) > 100
                    client = connect()
                    headers = {
                        "Origin": "https://" + url.netloc,
                        "X-RoomMic": join(link, source=("192.168.88.2", 0))["token"],
                    }
                    client.request("POST", "/stream", "", headers)
                    stream = client.getresponse()
                    assert stream.status == 200
                    headers["X-Session"] = json.loads(stream.readline())["session"]
                    assert json.loads(stream.readline())["ip"] == url.hostname
                    assert json.loads(stream.readline())["live"] == 0
                    command = connect()
                    command.request("POST", "/control", "t 9", headers)
                    assert command.getresponse().status == 204
                    assert any(
                        json.loads(stream.readline())["target"] == 9 for _ in range(25)
                    )
                    # There is no hardware sink or real mic in this isolated job.
                    unmute = connect()
                    unmute.request("POST", "/control", "u", headers)
                    assert unmute.getresponse().status == 204
                    assert any(
                        json.loads(stream.readline())["live"] == 1 for _ in range(25)
                    )
                    os.write(master, b"m\n")
                    assert any(
                        json.loads(stream.readline())["live"] == 0 for _ in range(25)
                    )
                    time.sleep(5)
                    nodes = subprocess.check_output(["pw-cli", "ls", "Node"])
                    assert b"roommic-receiver" in nodes
                    stream.close()
                    os.write(master, b"q\n")
                    assert cli.wait(timeout=5) == 0
                    print(
                        "Portable CLI, private IPv4, website, TLS controls and PipeWire registration passed"
                    )
                finally:
                    os.close(slave)
                    os.close(master)
                    cli.send_signal(signal.SIGINT)
                    cli.wait(timeout=5)
        finally:
            pipewire.terminate()
