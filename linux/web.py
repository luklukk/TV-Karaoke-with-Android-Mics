#!/usr/bin/env python3
"""Loopback-only control panel. PCM never passes through this process."""

import argparse
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import threading
import time
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = Path(__file__).resolve().parent
ENGINE = HERE if HERE.is_file() else HERE / "roommic-linux"
if not ENGINE.exists():
    ENGINE = HERE.parent / ".tools/roommic-linux"

COMMAND = re.compile(
    r"j [01]|[muq]|v (?:[0-9]{1,2}|100)|t (?:[2-9]|[1-7][0-9]|80)|c [1-4] (?:[mu]|[0-9]{1,2}|1[0-4][0-9]|150)"
    r"|e [1-4] [0-8] (?:[0-9]{1,2}|100)"
)


class Mixer(ThreadingHTTPServer):
    def __init__(self, port, command):
        super().__init__(("127.0.0.1", port), Panel)
        self.authority = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.authority
        self.key = secrets.token_urlsafe(32)
        self.command = command
        self.lock = threading.Lock()
        self.child = None
        self.session = None

    def send(self, session, command):
        with self.lock:
            if (
                not self.child
                or self.session != session
                or self.child.poll() is not None
            ):
                return False
            try:
                line = (command + "\n").encode()
                return os.write(self.child.stdin.fileno(), line) == len(line)
            except OSError:
                # Even emergency mute must fail closed if the pipe fills.
                self.child.terminate()
                return False

    def stop(self):
        with self.lock:
            child = self.child
            if child:
                child.stdin.close()
                try:
                    child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                child.stdout.close()
                self.child = self.session = None


class Panel(BaseHTTPRequestHandler):
    timeout = 3

    def log_message(self, *args):
        pass

    def headers_for(self, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; connect-src 'self' wss: ws:; frame-ancestors 'self'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()

    def do_GET(self):
        files = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/mixer.js": ("mixer.js", "text/javascript"),
            "/mixer.css": ("mixer.css", "text/css"),
            "/qr.js": ("qr.js", "text/javascript"),
            "/mic": ("mic.html", "text/html; charset=utf-8"),
            "/mic.js": ("mic.js", "text/javascript"),
            "/mic-art.js": ("mic-art.js", "text/javascript"),
            "/mic-themes.json": ("themes/mic-themes.json", "application/json"),
            "/mic.css": ("mic.css", "text/css"),
            "/boss.js": ("boss.js", "text/javascript"),
            "/boss.css": ("boss.css", "text/css"),
            "/mic-worklet.js": ("mic-worklet.js", "text/javascript"),
            "/roommic.svg": ("roommic.svg", "image/svg+xml"),
        }
        if self.headers.get("Host") != self.server.authority or self.path not in files:
            return self.send_error(404)
        name, mime = files[self.path]
        self.headers_for(mime)
        if HERE.is_file():
            with zipfile.ZipFile(HERE) as assets:
                self.wfile.write(assets.read("ui/" + name))
        else:
            self.wfile.write((HERE / "ui" / name).read_bytes())

    def do_POST(self):
        s = self.server
        if (
            self.headers.get("Host") != s.authority
            or self.headers.get("Origin") != s.origin
        ):
            return self.send_error(403)
        if self.path == "/join":
            return self.join()
        if not self.authorized():
            return self.send_error(403)
        if self.path.startswith("/service/"):
            return self.service_request()
        if self.path == "/stream":
            return self.stream()
        length = self.headers.get("Content-Length", "")
        if self.path != "/control" or not re.fullmatch("[0-9]{1,2}", length):
            return self.send_error(400)
        cmd = self.rfile.read(int(length)).decode("latin1")
        if not COMMAND.fullmatch(cmd):
            return self.send_error(400)
        self.send_response(204 if s.send(self.headers.get("X-Session"), cmd) else 409)
        self.end_headers()

    def authorized(self):
        return hmac.compare_digest(
            self.headers.get("X-RoomMic", "").encode(), self.server.key.encode()
        )

    def join(self):
        self.send_error(404)

    def service_request(self):
        self.send_error(404)

    def stream(self):
        # One tab owns one muted room. A previous tab cannot control its successor.
        s = self.server
        session = secrets.token_hex(16)
        with s.lock:
            if s.child:
                return self.send_error(409)
            try:
                p = subprocess.Popen(
                    s.command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
            except OSError:
                return self.send_error(503)
            s.child, s.session = p, session
        errors = []

        def drain():
            with p.stderr:
                for line in p.stderr:
                    errors[:] = [line.decode(errors="replace").strip()[:250]]

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        try:
            os.set_blocking(p.stdin.fileno(), False)
            self.headers_for("application/x-ndjson")
            self.wfile.write(json.dumps({"session": session}).encode() + b"\n")
            beat = 0
            for line in p.stdout:
                self.wfile.write(line)
                if time.monotonic() >= beat:
                    if not s.send(session, "heartbeat"):
                        break
                    beat = time.monotonic() + 1
            reader.join(timeout=0.25)
            if errors and p.poll() != 0:
                self.wfile.write(json.dumps({"error": errors[-1]}).encode() + b"\n")
        except (OSError, ValueError):
            pass
        finally:
            s.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=41749)
    parser.add_argument("--open", action="store_true", help="Open the local browser")
    parser.add_argument("--target", type=int, default=12)
    parser.add_argument("--quantum", type=int, default=128)
    parser.add_argument("--master", type=int, default=25)
    parser.add_argument("--bind", help="Receiver IP for audio only")
    parser.add_argument("--sink")
    parser.add_argument("--no-mdns", action="store_true")
    args = parser.parse_args()
    if not ENGINE.is_file():
        parser.error("Build the receiver with linux/build.sh first.")
    command = [
        str(ENGINE),
        "--panel",
        "--target",
        str(args.target),
        "--quantum",
        str(args.quantum),
        "--master",
        str(args.master),
    ]
    for flag in ("bind", "sink"):
        if getattr(args, flag):
            command += ["--" + flag, getattr(args, flag)]
    if args.no_mdns:
        command.append("--no-mdns")
    try:
        server = Mixer(args.port, command)
    except OSError as exc:
        parser.error(f"{exc}. Try --port 41750.")
    with server:
        url = server.origin + "/#" + server.key
        print("Open this private link on the NUC:", url, flush=True)
        if args.open:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.stop()


if __name__ == "__main__":
    main()
