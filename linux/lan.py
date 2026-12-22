#!/usr/bin/env python3
"""Run the RoomMic receiver and serve a shared HTTPS mixer on a private LAN."""

import argparse
import hashlib
import hmac
from http.server import ThreadingHTTPServer
from ipaddress import IPv4Address, IPv4Network
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time

from web import Panel, ENGINE
import mic_bridge
from roles import Roles
import routes

AUDIO_PORT = 41748
DISCOVERY_PORT = 41747
DISCOVERY_PROBE = b"ROOMMIC?"

PRIVATE = tuple(
    IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


def private(ip):
    return any(IPv4Address(ip) in network for network in PRIVATE)


def address():
    # No external probe or DNS lookup. Prefer the default route on multi-NIC hosts.
    routes = json.loads(
        subprocess.check_output(["ip", "-j", "-4", "route", "show", "default"])
    )
    preferred = [r.get("dev") for r in sorted(routes, key=lambda r: r.get("metric", 0))]
    devices = json.loads(
        subprocess.check_output(["ip", "-j", "-4", "addr", "show", "up"])
    )
    for name in preferred + [d["ifname"] for d in devices]:
        for dev in devices:
            if dev["ifname"] == name:
                for info in dev["addr_info"]:
                    if private(info["local"]):
                        return info["local"]
    raise ValueError("No private IPv4 address found")


def generate_certificate(host, cert, key, days):
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:prime256v1",
            "-noenc",
            "-days",
            str(days),
            "-subj",
            "/CN=RoomMic LAN",
            "-addext",
            f"subjectAltName=IP:{host}",
            "-addext",
            "basicConstraints=critical,CA:FALSE",
            "-addext",
            "extendedKeyUsage=serverAuth",
            "-keyout",
            key,
            "-out",
            cert,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )


def tls_context(host, cert=None, key=None):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    with tempfile.TemporaryDirectory() as folder:
        if not cert:
            cert, key = Path(folder) / "server.pem", Path(folder) / "server.key"
            generate_certificate(host, cert, key, 30)
        context.load_cert_chain(cert, key)
        leaf = (
            Path(cert).read_text().split("-----END CERTIFICATE-----")[0]
            + "-----END CERTIFICATE-----"
        )
        fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(leaf)).hexdigest().upper()
    return context, fingerprint


class Room:
    """Drain the native pipe independently of remote clients. Only keep the latest meter frame."""

    def __init__(self, command):
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.error = ""
        self.errors = threading.Thread(target=self.drain, daemon=True)
        self.errors.start()
        os.set_blocking(self.process.stdin.fileno(), False)
        self.changed = threading.Condition()
        self.clients = set()
        self.unattended_since = time.monotonic()
        self.info = self.latest = None
        self.ended = False
        self.thread = threading.Thread(target=self.read, daemon=True)
        self.thread.start()

    def drain(self):
        # Keep the engine's messages in the log and its last one for the window.
        with self.process.stderr as stream:
            for line in stream:
                text = line.decode(errors="replace").strip()
                self.error = text[:250] or self.error
                print(text, file=sys.stderr, flush=True)

    def write(self, line):
        with self.changed:
            if self.ended or self.process.poll() is not None:
                return False
            try:
                data = (line + "\n").encode()
                return os.write(self.process.stdin.fileno(), data) == len(data)
            except OSError:
                self.process.terminate()
                return False

    def read(self):
        beat = 0
        try:
            with self.process.stdout as stream:
                for line in stream:
                    with self.changed:
                        if self.info is None:
                            self.info = line
                        else:
                            self.latest = line
                        self.changed.notify_all()
                    if time.monotonic() >= beat:
                        if not self.write("heartbeat"):
                            break
                        beat = time.monotonic() + 1
        finally:
            with self.changed:
                self.process.stdin.close()
                try:
                    self.process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
                self.errors.join(timeout=0.5)
                self.ended = True
                self.changed.notify_all()

    def detach(self, session):
        with self.changed:
            self.clients.discard(session)
            if not self.clients:
                self.write("m")
                self.unattended_since = time.monotonic()

    def close(self):
        self.write("q")
        self.thread.join(timeout=2)
        if self.thread.is_alive():
            self.process.kill()
            self.thread.join(timeout=2)


class RemotePanel(Panel):
    def do_GET(self):
        if self.path == "/mic-ws":
            return mic_bridge.serve_mic_websocket(self, self.server, AUDIO_PORT)
        return super().do_GET()

    def authorized(self):
        return self.server.roles.is_boss(self.headers.get("X-RoomMic", ""))

    def join(self):
        length = self.headers.get("Content-Length", "")
        if not length.isascii() or not length.isdigit() or int(length) > 256:
            return self.send_error(400)
        try:
            data = json.loads(self.rfile.read(int(length)))
            code, known = data.get("code"), data.get("token")
        except (ValueError, AttributeError):
            return self.send_error(400)
        token, error = self.server.admit(self.client_address[0], code, known)
        if error:
            return self.send_error(error[0])
        self.reply({"token": token, "boss": self.server.roles.is_boss(token)})

    def service_request(self):
        # Panel.do_POST has already checked the host, origin and boss.
        server = self.server
        if self.path == "/service/status":
            return self.reply(server.status())
        if self.headers.get("X-RoomMic-Instance") != server.instance:
            return self.send_error(409)
        if self.path == "/service/audio":
            if not server.checking.acquire(blocking=False):
                return self.send_error(429)
            try:
                return self.reply(routes.read_routes())
            finally:
                server.checking.release()
        if self.path == "/service/check":
            if not server.checking.acquire(blocking=False):
                return self.send_error(429)
            try:
                if time.monotonic() >= server.next_check:
                    import manage

                    try:
                        # The service can install only signed stable releases. Anyone
                        # else installs the package by hand, so show the newest one.
                        newest = manage.latest() if server.managed else manage.newest()
                        server.result = {
                            "latest": newest,
                            "available": bool(
                                newest
                                and manage.number(newest)
                                > manage.number(server.version)
                            ),
                        }
                        server.next_check = time.monotonic() + 60
                    except (OSError, ValueError, KeyError, TypeError):
                        return self.send_error(502)
                return self.reply(server.result)
            finally:
                server.checking.release()
        if self.path != "/service/restart" or not server.managed:
            return self.send_error(404)
        if self.headers.get("X-RoomMic-Confirm") != "restart":
            return self.send_error(400)
        with server.lock:
            if server.stopping:
                return self.send_error(409)
            server.stopping = True
            import daemon_state

            daemon_state.save(daemon_state.STATE / "boss", server.roles.boss or "")
            if server.room:
                server.room.write("m")
        # The packaged unit has Restart=always. Exit gracefully after the
        # acknowledgement and stream notification. No shell or root access.
        threading.Timer(0.6, server.shutdown).start()
        self.reply({"restarting": True})

    def reply(self, data):
        self.headers_for("application/json")
        self.wfile.write(json.dumps(data).encode())

    def stream(self):
        if self.server.monitor:
            from daemon_state import gate

            with gate() as allowed:
                if not allowed:
                    return self.send_error(503)
                return self.share()
        return self.share()

    def share(self):
        server = self.server
        session = secrets.token_hex(16)
        token = self.headers["X-RoomMic"]
        try:
            room = server.start_room(
                allow_start=self.headers.get("X-RoomMic-Start") == "1", boss=token
            )
            if room is None:
                return self.send_error(409, "No active room")
        except OSError:
            return self.send_error(503)
        with room.changed:
            if (
                not room.changed.wait_for(lambda: room.info or room.ended, timeout=5)
                or not room.info
            ):
                return self.send_error(503)
            room.clients.add(session)
        server.roles.connect(token, session)
        try:
            self.headers_for("application/x-ndjson")
            self.wfile.write(json.dumps({"session": session}).encode() + b"\n" + room.info)
            last = None
            while True:
                if server.stopping:
                    self.wfile.write(b'{"restarting":true}\n')
                    break
                if not server.roles.is_boss(token):
                    self.wfile.write(b'{"error":"Someone else is the boss now."}\n')
                    break
                with room.changed:
                    if not room.changed.wait_for(
                        lambda: room.latest is not last or room.ended, timeout=5
                    ):
                        break
                    if room.ended:
                        break
                    last = room.latest
                self.wfile.write(last)
        except OSError:
            pass
        finally:
            server.roles.disconnect(token, session)
            room.detach(session)


class DiscoveryResponder:
    """Reply to private-LAN UDP discovery probes without exposing secrets or needing Avahi."""

    def __init__(self, host, port=DISCOVERY_PORT, audio_port=AUDIO_PORT):
        self.host = host
        self.reply = f"ROOMMIC!{audio_port} {host}".encode()
        self.loopback_only = not private(host)
        self.sock = None
        self.stopped = threading.Event()
        self.thread = None
        bind_ip = "0.0.0.0" if private(host) else host
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((bind_ip, port))
            sock.settimeout(0.4)
        except OSError:
            sock.close()
            return
        self.sock = sock
        self.port = sock.getsockname()[1]
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        while not self.stopped.is_set() and self.sock:
            try:
                data, peer = self.sock.recvfrom(64)
            except socket.timeout:
                continue
            except OSError:
                break
            if data != DISCOVERY_PROBE:
                continue
            peer_ip = peer[0]
            if self.loopback_only:
                if peer_ip != "127.0.0.1":
                    continue
            elif not private(peer_ip):
                continue
            try:
                self.sock.sendto(self.reply, peer)
            except OSError:
                pass

    def close(self):
        self.stopped.set()
        sock = self.sock
        self.sock = None
        if sock:
            try:
                sock.close()
            except OSError:
                pass
        if self.thread:
            self.thread.join(timeout=1.0)
            self.thread = None


class LanMixer(ThreadingHTTPServer):
    request_queue_size = 32

    def __init__(self, host, port, command, context, discovery_port=DISCOVERY_PORT, on_demand=False):
        self.context = context
        self.command = command
        self.roles = Roles()
        self.misses = {}
        self.console = False
        self.shown = None
        self.lock = threading.Lock()
        self.room = None
        self.stopping = False
        self.monitor = None
        self.instance = secrets.token_hex(16)
        self.checking = threading.Lock()
        self.next_check = 0
        self.result = None
        import manage

        self.version = manage.version(manage.BASE)
        self.channel = manage.PREFIX
        self.slots = threading.BoundedSemaphore(32)
        self.mic_slots = threading.BoundedSemaphore(4)
        super().__init__((host, port), RemotePanel)
        self.host = host
        self.fingerprint = ""
        self.on_demand = on_demand
        self.idle_grace = 10
        self.discovery_port = 0 if port == 0 and discovery_port is not None else discovery_port
        self.discovery = None
        if not self.on_demand:
            self.start_discovery()

        # Browsers omit the default HTTPS port from Host and Origin.
        self.authority = host if self.server_port == 443 else f"{host}:{self.server_port}"
        self.origin = "https://" + self.authority

    def start_discovery(self):
        if self.discovery is None and self.discovery_port is not None:
            self.discovery = DiscoveryResponder(self.host, self.discovery_port)

    def stop_discovery(self):
        if self.discovery:
            self.discovery.close()
            self.discovery = None

    @property
    def managed(self):
        return bool(
            self.monitor
            and os.environ.get("NOTIFY_SOCKET")
            and os.environ.get("INVOCATION_ID")
        )

    def status(self):
        room = self.room
        return {
            "instance": self.instance,
            "managed": self.managed,
            "onDemand": self.on_demand,
            "active": room is not None and not room.ended,
            "version": self.version,
            "channel": self.channel,
            "restarting": self.stopping,
        }

    def code(self):
        room = self.room
        if room is None or room.ended or not room.info:
            return ""
        return json.loads(room.info).get("code", "")

    def join_link(self):
        code = self.code()
        return self.origin + "/mic" + ("#" + code if code else "")

    def admit(self, ip, code, token=None):
        """Check a room code. Return the guest's token, or a status and a message."""
        now = time.monotonic()
        with self.lock:
            self.misses = {k: v for k, v in self.misses.items() if v[1] > now}
            count, until = self.misses.get(ip, (0, now + 60))
            if count >= 10:
                return None, (429, "Too many wrong codes. Wait a minute.")
            expected = mic_bridge.normalize_code(self.code())
            if not expected:
                return None, (409, "No room is open.")
            known = isinstance(code, str) and code.isascii()
            supplied = mic_bridge.normalize_code(code) if known else ""
            if not hmac.compare_digest(supplied, expected):
                self.misses[ip] = (count + 1, until)
                return None, (403, "Wrong room code")
            return self.roles.join(token if isinstance(token, str) else None), None

    def service_actions(self):
        self.roles.tick()
        if self.console and self.code() and self.shown != self.join_link():
            self.shown = self.join_link()
            print("Join link", self.shown, flush=True)
        # The desktop app keeps HTTPS reachable between rooms. Only its window
        # and the boss's mixer own a room. Guest mics cannot prolong a session after the hosts leave.
        if self.on_demand:
            with self.lock:
                room = self.room
                if room:
                    with room.changed:
                        expired = not room.clients and (
                            time.monotonic() - room.unattended_since >= self.idle_grace
                        )
                    if room.ended or expired:
                        if not room.ended:
                            room.close()
                        self.room = None
                        self.stop_discovery()
        if self.monitor:
            self.monitor.tick()

    def verify_request(self, request, client_address):
        return private(client_address[0]) or client_address[0] == "127.0.0.1"

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            return self.shutdown_request(request)
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            request.settimeout(3)
            if hasattr(socket, "TCP_USER_TIMEOUT"):
                request.setsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT, 5000)
            with self.context.wrap_socket(request, server_side=True) as secure:
                self.finish_request(secure, client_address)
        except OSError:
            pass
        finally:
            request.close()
            self.slots.release()

    def start_room(self, allow_start=True, boss=None):
        with self.lock:
            if self.stopping:
                raise OSError("Shutting down")
            if self.room is None or self.room.ended:
                if self.on_demand and not allow_start:
                    return None
                self.room = Room(self.command)
                # A new room gets a new boss, unless the last one opened it.
                self.roles.reset(boss)
                self.start_discovery()
            return self.room

    def send(self, session, command):
        with self.lock:
            room = self.room
            if self.stopping or not room:
                return False
            with room.changed:
                return session in room.clients and room.write(command)

    def stop(self):
        with self.lock:
            self.stopping = True
            if self.room:
                self.room.close()
        self.stop_discovery()


def follow(server):
    # The desktop window holds this pipe open. It closes even if the window crashes.
    while os.read(sys.stdin.fileno(), 1024):
        pass
    server.shutdown()


def console(server):
    # Read a canonical TTY directly so Ctrl+C can exit while the console waits.
    while line := os.read(sys.stdin.fileno(), 1024):
        if line.strip() == b"m":
            with server.lock:
                if server.room:
                    server.room.write("m")
        if line.strip() == b"q":
            server.shutdown()
            return


def saved_settings(path=None):
    """Optional per-user defaults. Explicit command-line flags win."""
    path = path or Path.home() / ".config/roommic-lan/settings.json"
    defaults = {"bind": "", "sink": "", "quantum": 128, "target": 12, "master": 25}
    try:
        settings = json.loads(path.read_text())
    except FileNotFoundError:
        settings = {}
    if not isinstance(settings, dict) or settings.keys() - defaults.keys():
        raise ValueError("Expected an object with only " + ", ".join(defaults))
    result = {**defaults, **settings}
    for name, default in defaults.items():
        # type() also rejects booleans, which are integers in Python.
        if type(result[name]) is not type(default):
            kind = "an integer" if type(default) is int else "a string"
            raise ValueError(f"{name} must be {kind}")
    if result["quantum"] not in (64, 96, 128, 256, 512):
        raise ValueError("Choose a quantum of 64, 96, 128, 256 or 512 frames")
    if not 2 <= result["target"] <= 80 or not 1 <= result["master"] <= 100:
        raise ValueError("Use a target of 2–80 ms and master of 1–100 percent")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bind", help="NUC private IPv4 address for the mixer and audio (default auto)"
    )
    parser.add_argument("--port", type=int, default=41749)
    parser.add_argument(
        "--cert", help="Existing PEM certificate with the NUC IP in its SAN"
    )
    parser.add_argument("--key-file", help="PEM private key for --cert")
    parser.add_argument("--quantum", type=int)
    parser.add_argument("--target", type=int)
    parser.add_argument("--master", type=int)
    parser.add_argument("--sink")
    parser.add_argument("--no-mdns", action="store_true")
    parser.add_argument("--service", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--desktop", action="store_true", help=argparse.SUPPRESS)
    try:
        parser.set_defaults(**saved_settings())
    except (OSError, ValueError) as error:
        parser.error(f"Invalid settings.json in ~/.config/roommic-lan: {error}")
    args = parser.parse_args()
    if not ENGINE.is_file():
        parser.error("Build the receiver with linux/build.sh first.")
    if bool(args.cert) != bool(args.key_file):
        parser.error("Use --cert and --key-file together.")
    try:
        host = args.bind or address()
        if not private(host):
            parser.error("Select a private LAN IPv4 address with --bind.")
        if not 0 <= args.port <= 65535:
            parser.error("Invalid port")
        if args.service or args.desktop:
            import daemon_state

            # The window and the service share one saved certificate.
            daemon_state.initialize()
            if not args.cert:
                args.cert, args.key_file = daemon_state.certificate(host)
        context, fingerprint = tls_context(host, args.cert, args.key_file)
        command = [
            str(ENGINE),
            "--panel",
            "--bind",
            host,
            "--quantum",
            str(args.quantum),
            "--target",
            str(args.target),
            "--master",
            str(args.master),
        ]
        if args.no_mdns:
            command.append("--no-mdns")
        if args.sink:
            command.extend(["--sink", args.sink])
        with LanMixer(host, args.port, command, context, on_demand=args.desktop) as server:
            server.fingerprint = fingerprint
            try:
                if not server.on_demand:
                    room = server.start_room()
                    with room.changed:
                        if (
                            not room.changed.wait_for(lambda: room.info or room.ended, 6)
                            or not room.info
                        ):
                            parser.error(
                                "Receiver did not start. Check audio device access and quit any other receiver."
                            )
                    if args.service:
                        with room.changed:
                            if (
                                not room.changed.wait_for(
                                    lambda: room.latest or room.ended, 6
                                )
                                or not room.latest
                            ):
                                parser.error("No receiver status received")
                if args.service or args.desktop:
                    server.monitor = daemon_state.Monitor(server, fingerprint)
                    print(
                        "RoomMic ready. Run roommic-service link as the audio user.",
                        flush=True,
                    )
                    if args.desktop:
                        threading.Thread(target=follow, args=(server,), daemon=True).start()
                else:
                    print(
                        "RoomMic LAN • starts muted • m + Enter mutes, q + Enter stops"
                    )
                    print("Certificate SHA-256", fingerprint)
                    server.console = True
                    server.service_actions()
                    if sys.stdin.isatty():
                        threading.Thread(
                            target=console, args=(server,), daemon=True
                        ).start()
                if Path(__file__).parent.is_file():
                    from local_panel import listen

                    with listen(server):
                        server.serve_forever()
                else:
                    server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.stop()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(f"{exc}. Check --bind, --port, OpenSSL and iproute2.")


if __name__ == "__main__":
    main()
