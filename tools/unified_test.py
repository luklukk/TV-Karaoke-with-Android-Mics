"""Verify desktop attachment to the packaged systemd service on a virtual display."""

import hashlib
import http.client
import json
import os
import ssl
import subprocess
import time
from urllib.parse import urlsplit

from join import join


def run(*args):
    return subprocess.check_output(args, text=True, timeout=30)


link = run("roommic", "service", "link")
assert link == run("roommic-service", "link")
assert run("roommic-lan", "--help")
url = urlsplit(link.split()[-1])


def connect():
    conn = http.client.HTTPSConnection(
        url.hostname, url.port, timeout=4, context=ssl._create_unverified_context()
    )
    conn.connect()
    assert (
        hashlib.sha256(conn.sock.getpeercert(True)).hexdigest().upper()
        == link.split()[-2]
    )
    return conn


headers = {"Origin": "https://" + url.netloc, "X-RoomMic": join(link.split()[-1])["token"]}
client = connect()
client.request("POST", "/stream", "", headers)
stream = client.getresponse()
assert stream.status == 200
headers["X-Session"] = json.loads(stream.readline())["session"]
code = json.loads(stream.readline())["code"]
assert not json.loads(stream.readline())["live"]
env = dict(os.environ, WEBKIT_DISABLE_DMABUF_RENDERER="1", LIBGL_ALWAYS_SOFTWARE="1")
app = subprocess.Popen(["roommic", "gui"], env=env)
try:
    time.sleep(6)
    assert app.poll() is None
    run("xdotool", "search", "--onlyvisible", "--name", "RoomMic", "windowfocus")
    run("xdotool", "mousemove", "1020", "668")
    time.sleep(0.35)
    run("xdotool", "click", "1")

    def state(live):
        for _ in range(250):
            if json.loads(stream.readline())["live"] == live:
                return
        raise AssertionError("Desktop did not change the LAN master's state")

    state(1)
    run("xdotool", "key", "Escape")
    state(0)
finally:
    app.terminate()
    app.wait(timeout=5)
time.sleep(1)
assert run("roommic-service", "link") == link
command = connect()
command.request("POST", "/control", "t 11", headers)
assert command.getresponse().status == 204
assert any(json.loads(stream.readline())["target"] == 11 for _ in range(100))
second = connect()
second.request("POST", "/stream", "", headers)
again = second.getresponse()
assert again.status == 200
again.readline()
assert json.loads(again.readline())["code"] == code
print(
    "Tauri changed the shared master, and closing it preserved the LAN room and phone code."
)
