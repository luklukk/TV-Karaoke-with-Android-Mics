"""Attach a same-user desktop to the running LAN room without exposing another TCP port."""

from contextlib import contextmanager, nullcontext
from pathlib import Path
import os
import json
import secrets
import select
import socket
import socketserver
import threading
import time
from web import COMMAND


class Desktop(socketserver.StreamRequestHandler):
    def fail(self, message):
        try:
            self.wfile.write(json.dumps({"error": message}).encode() + b"\n")
        except OSError:
            pass

    def handle(self):
        from daemon_state import gate

        server = self.server.mixer
        with gate() if server.monitor else nullcontext(True) as allowed:
            if not allowed:
                return
            try:
                room = server.start_room()
            except OSError as error:
                return self.fail(str(error))
            session = secrets.token_hex(16)
            with room.changed:
                if (
                    not room.changed.wait_for(lambda: room.info or room.ended, 5)
                    or room.ended
                ):
                    return self.fail(room.error or "Receiver did not start")
                room.clients.add(session)
            try:
                self.request.settimeout(2)
                self.wfile.write(
                    json.dumps(
                        {
                            **json.loads(room.info),
                            "shared": not server.on_demand,
                            "onDemand": server.on_demand,
                            "mic": server.origin + "/mic",
                            "link": server.origin + "/#" + server.key,
                            "fingerprint": server.fingerprint,
                        }
                    ).encode()
                    + b"\n"
                )
                last = None
                buffer = b""
                beat = time.monotonic()
                while not room.ended and time.monotonic() - beat < 4:
                    if select.select([self.request], [], [], 0.025)[0]:
                        data = self.request.recv(512)
                        if not data:
                            return
                        buffer += data
                        while b"\n" in buffer:
                            raw, buffer = buffer.split(b"\n", 1)
                            command = raw.decode("latin1")
                            if command == "heartbeat":
                                beat = time.monotonic()
                            elif COMMAND.fullmatch(command):
                                server.send(session, command)
                        if len(buffer) > 128:
                            return
                    frame = room.latest
                    if frame is not None and frame is not last:
                        self.wfile.write(frame)
                        last = frame
                if room.ended and room.process.returncode:
                    self.fail(room.error or "Receiver stopped unexpectedly")
            except OSError:
                pass
            finally:
                room.detach(session)


@contextmanager
def listen(mixer):
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        yield
        return
    directory = Path(runtime) / "roommic-lan"
    directory.mkdir(mode=0o700, exist_ok=True)
    stat = directory.stat()
    if directory.is_symlink() or stat.st_uid != os.getuid() or stat.st_mode & 0o077:
        raise PermissionError("Expected a private RoomMic runtime directory")
    path = directory / "panel.sock"
    if path.is_socket():
        with socket.socket(socket.AF_UNIX) as check:
            try:
                check.connect(str(path))
            except ConnectionRefusedError:
                path.unlink()
            else:
                raise OSError("A LAN mixer is already running for this account")
    with socketserver.ThreadingUnixStreamServer(str(path), Desktop) as server:
        server.daemon_threads = True
        server.mixer = mixer
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield
        finally:
            server.shutdown()
            path.unlink(missing_ok=True)
