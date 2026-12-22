"""Zero-dependency WebSocket-to-RoomMic-UDP bridge using stdlib + OpenSSL libcrypto."""

import base64
import ctypes
import ctypes.util
import hashlib
import json
import re
import secrets
import socket
import struct
import threading
import time

WS_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
VALID_FRAME_BYTES = {96, 192, 240, 480, 960}  # 48, 96, 120, 240, 480 PCM16 frames
EVP_CTRL_GCM_GET_TAG = 0x10
KEY_SALT = b"roommic-v1"
KEY_ITERATIONS = 10000

_CRYPTO = None
_CRYPTO_LOCK = threading.Lock()


def _load_crypto():
    global _CRYPTO
    if _CRYPTO is not None:
        return _CRYPTO
    with _CRYPTO_LOCK:
        if _CRYPTO is not None:
            return _CRYPTO
        candidates = [
            "libcrypto.so.3",
            "libcrypto.so.1.1",
            "libcrypto.so",
            "/opt/homebrew/opt/openssl@3/lib/libcrypto.3.dylib",
            "/usr/local/opt/openssl@3/lib/libcrypto.3.dylib",
        ]
        found = ctypes.util.find_library("crypto")
        if found:
            candidates.append(found)
        lib = None
        for name in candidates:
            try:
                lib = ctypes.CDLL(name)
                if hasattr(lib, "EVP_aes_128_gcm"):
                    break
                lib = None
            except OSError:
                continue
        if lib is None:
            raise RuntimeError("OpenSSL libcrypto not found for AES-128-GCM")
        lib.EVP_CIPHER_CTX_new.restype = ctypes.c_void_p
        lib.EVP_CIPHER_CTX_free.argtypes = [ctypes.c_void_p]
        lib.EVP_aes_128_gcm.restype = ctypes.c_void_p
        lib.EVP_EncryptInit_ex.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
        ]
        lib.EVP_EncryptInit_ex.restype = ctypes.c_int
        lib.EVP_EncryptUpdate.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int),
            ctypes.c_char_p,
            ctypes.c_int,
        ]
        lib.EVP_EncryptUpdate.restype = ctypes.c_int
        lib.EVP_EncryptFinal_ex.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int),
        ]
        lib.EVP_EncryptFinal_ex.restype = ctypes.c_int
        lib.EVP_CIPHER_CTX_ctrl.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_void_p,
        ]
        lib.EVP_CIPHER_CTX_ctrl.restype = ctypes.c_int
        _CRYPTO = lib
        return lib


def normalize_code(raw):
    return re.sub(r"[\s\-:]+", "", raw or "").upper()


def derive_room_key(secret):
    clean = normalize_code(secret)
    if len(clean) == 32 and all(c in "0123456789ABCDEF" for c in clean):
        return bytes.fromhex(clean)
    if not (4 <= len(clean) <= 20 and all(c.isalnum() and c.isascii() for c in clean)):
        raise ValueError("Invalid room code")
    return hashlib.pbkdf2_hmac("sha256", clean.encode("ascii"), KEY_SALT, KEY_ITERATIONS, 16)


class AesGcmSender:
    """Encrypts little-endian PCM16 frames into RoomMic UDP packets."""

    def __init__(self, secret, stream_id=None):
        self.lib = _load_crypto()
        self.key = derive_room_key(secret)
        self.stream_id = secrets.randbits(64) if stream_id is None else int(stream_id)
        self.seq = 0
        self.ctx = self.lib.EVP_CIPHER_CTX_new()
        if not self.ctx:
            raise RuntimeError("EVP_CIPHER_CTX_new failed")
        self.cipher = self.lib.EVP_aes_128_gcm()
        self.out_buf = ctypes.create_string_buffer(1024)
        self.tag_buf = ctypes.create_string_buffer(16)
        self.written = ctypes.c_int(0)

    def pack(self, pcm_bytes):
        body_len = len(pcm_bytes)
        if body_len not in VALID_FRAME_BYTES:
            raise ValueError("Invalid PCM frame size")
        frames = body_len // 2
        if self.seq >= 0x80000000:
            self.stream_id = secrets.randbits(64)
            self.seq = 0
        header = struct.pack("!QIQ", self.stream_id, self.seq, self.seq * frames)
        self.seq += 1

        lib = self.lib
        if lib.EVP_EncryptInit_ex(self.ctx, self.cipher, None, self.key, header[:12]) != 1:
            raise RuntimeError("EVP_EncryptInit_ex failed")
        if lib.EVP_EncryptUpdate(self.ctx, None, ctypes.byref(self.written), header, 20) != 1:
            raise RuntimeError("EVP_EncryptUpdate AAD failed")
        if lib.EVP_EncryptUpdate(self.ctx, self.out_buf, ctypes.byref(self.written), pcm_bytes, body_len) != 1:
            raise RuntimeError("EVP_EncryptUpdate body failed")
        n1 = self.written.value
        final_len = ctypes.c_int(0)
        if lib.EVP_EncryptFinal_ex(self.ctx, ctypes.byref(self.out_buf, n1), ctypes.byref(final_len)) != 1:
            raise RuntimeError("EVP_EncryptFinal_ex failed")
        if n1 + final_len.value != body_len:
            raise RuntimeError("Unexpected ciphertext length")
        if lib.EVP_CIPHER_CTX_ctrl(self.ctx, EVP_CTRL_GCM_GET_TAG, 16, self.tag_buf) != 1:
            raise RuntimeError("EVP_CTRL_GCM_GET_TAG failed")
        return header + self.out_buf.raw[:body_len] + self.tag_buf.raw

    def close(self):
        if self.ctx:
            self.lib.EVP_CIPHER_CTX_free(self.ctx)
            self.ctx = None


def _read_exact(sock, n):
    if n == 0:
        return b""
    buf = bytearray(n)
    view = memoryview(buf)
    got = 0
    while got < n:
        chunk = sock.recv_into(view[got:])
        if chunk == 0:
            raise EOFError("WebSocket closed")
        got += chunk
    return bytes(buf)


def ws_unmask(payload, mask_bytes):
    n = len(payload)
    if n == 0:
        return b""
    rep = (mask_bytes * ((n + 3) // 4))[:n]
    return (int.from_bytes(payload, "big") ^ int.from_bytes(rep, "big")).to_bytes(n, "big")


def ws_send(sock, opcode, payload=b""):
    n = len(payload)
    if n < 126:
        head = bytes([0x80 | opcode, n])
    elif n < 65536:
        head = struct.pack("!BBH", 0x80 | opcode, 126, n)
    else:
        head = struct.pack("!BBQ", 0x80 | opcode, 127, n)
    sock.sendall(head + payload)


def ws_recv(sock, max_len=2048):
    head = _read_exact(sock, 2)
    b0, b1 = head[0], head[1]
    opcode = b0 & 0x0F
    masked = (b1 & 0x80) != 0
    length = b1 & 0x7F
    if not masked:
        raise ValueError("Client WebSocket frame must be masked")
    if length == 126:
        length = struct.unpack("!H", _read_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", _read_exact(sock, 8))[0]
    if length > max_len:
        raise ValueError("WebSocket frame too large")
    mask = _read_exact(sock, 4)
    payload = _read_exact(sock, length)
    return opcode, ws_unmask(payload, mask)


def ws_accept(handler):
    upgrade = (handler.headers.get("Upgrade") or "").lower()
    conn_hdr = (handler.headers.get("Connection") or "").lower()
    ws_key = (handler.headers.get("Sec-WebSocket-Key") or "").strip()
    if upgrade != "websocket" or "upgrade" not in conn_hdr or not ws_key:
        handler.send_error(400)
        return False
    accept = base64.b64encode(hashlib.sha1(ws_key.encode("ascii") + WS_GUID).digest()).decode("ascii")
    response = (
        "HTTP/1.1 101 Switching Protocols\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
    ).encode("ascii")
    handler.connection.sendall(response)
    try:
        handler.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except OSError:
        pass
    return True


def serve_mic_websocket(handler, server, audio_port=41748):
    """Authenticate a guest browser mic with the room code and stream PCM16 to roommic-linux."""
    if handler.headers.get("Host") != server.authority:
        return handler.send_error(403)
    origin = handler.headers.get("Origin")
    if origin != server.origin:
        return handler.send_error(403)
    if not server.mic_slots.acquire(blocking=False):
        return handler.send_error(503)

    sock = handler.connection
    udp = None
    sender = None
    token = None
    session = secrets.token_hex(16)
    try:
        with server.lock:
            room = server.room
            if server.stopping or not room or room.ended:
                handler.send_error(503)
                return
        with room.changed:
            if not room.changed.wait_for(lambda: room.info or room.ended, timeout=3) or not room.info:
                handler.send_error(503)
                return
            room_info = json.loads(room.info.decode("utf-8"))
            expected = normalize_code(room_info.get("code", ""))
        if not expected:
            handler.send_error(503)
            return

        if not ws_accept(handler):
            return
        handler.close_connection = True
        sock.settimeout(4.0)

        # First frame must be JSON auth containing the 6-char room code.
        opcode, raw = ws_recv(sock, max_len=256)
        if opcode != 0x1:
            ws_send(sock, 0x8, struct.pack("!H", 1008))
            return
        auth = json.loads(raw.decode("utf-8"))
        code = auth.get("code") if isinstance(auth, dict) else None
        known = auth.get("token") if isinstance(auth, dict) else None
        phone = handler.client_address[0]
        token, error = server.admit(phone, code, known)
        if error:
            ws_send(sock, 0x1, json.dumps({"ok": False, "error": error[1]}).encode())
            ws_send(sock, 0x8, struct.pack("!H", 1008))
            return

        target_host = server.host
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.bind((target_host, 0))
        sender = AesGcmSender(expected)
        # Name the phone behind this port so it can get its previous mic number back.
        room.write(f"p {target_host} {udp.getsockname()[1]} {phone}")
        server.roles.connect(token, session)
        boss = server.roles.is_boss(token)
        ws_send(
            sock,
            0x1,
            json.dumps(
                {"ok": True, "frames": 96, "rate": 48000, "token": token, "boss": boss}
            ).encode(),
        )

        sock.settimeout(1.0)
        heard = time.monotonic()
        while not server.stopping and not room.ended:
            try:
                opcode, payload = ws_recv(sock, max_len=2048)
            except socket.timeout:
                # A phone that lost Wi-Fi never says goodbye. Free its place.
                if time.monotonic() - heard > 10:
                    break
                continue
            heard = time.monotonic()
            if opcode == 0x8:  # Close
                ws_send(sock, 0x8, b"")
                break
            if opcode == 0x9:  # Ping
                ws_send(sock, 0xA, payload)
                continue
            if opcode == 0x2:  # Binary audio or 8-byte RTT ping
                n = len(payload)
                if n == 8:
                    ws_send(sock, 0x2, payload)
                    if server.roles.is_boss(token) != boss:
                        boss = not boss
                        ws_send(sock, 0x1, json.dumps({"boss": boss}).encode())
                elif n in VALID_FRAME_BYTES:
                    pkt = sender.pack(payload)
                    udp.sendto(pkt, (target_host, audio_port))
    except (EOFError, OSError, ValueError, json.JSONDecodeError, RuntimeError):
        pass
    finally:
        server.roles.disconnect(token, session)
        if sender:
            sender.close()
        if udp:
            try:
                udp.close()
            except OSError:
                pass
        server.mic_slots.release()
