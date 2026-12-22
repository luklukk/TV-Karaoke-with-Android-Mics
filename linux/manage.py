"""Manage the per-user RoomMic service and signed portable updates."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile

BASE = Path(__file__).resolve().parent
BUNDLED = BASE.is_file()
PREFIX = "roommic-v" if BUNDLED else "lan-v"
if not BUNDLED:
    sys.path.insert(0, str(BASE))
from daemon_state import STATE, initialize, save, gate

REPO = "luklukk/TV-Karaoke-with-Android-Mics"
SERVICE = "roommic-lan.service"
TIMER = "roommic-update.timer"
KEY = BASE / "service/release.pem"
VERSION = r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}"


def number(value):
    if not re.fullmatch(VERSION, value):
        raise ValueError("Invalid release version")
    return tuple(map(int, value.split(".")))


def asset_name(candidate):
    if BUNDLED:
        return f"roommic-{candidate}-linux-amd64"
    return f"roommic-lan-{candidate}-amd64.tar.gz"


def version(folder):
    if folder.is_file():
        with zipfile.ZipFile(folder) as data:
            value = data.read("VERSION").decode().strip()
    else:
        value = (folder / "VERSION").read_text().strip()
    number(value)
    return value


def current():
    selected = STATE / "current"
    if selected.is_symlink() and selected.is_dir():
        target = selected.resolve()
        if BUNDLED and not (target / "roommic").is_file():
            return BASE
        if number(version(target)) >= number(version(BASE)):
            return target
    return BASE


def ctl(*args, check=True):
    return subprocess.run(["systemctl", "--user", *args], check=check).returncode == 0


def download(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": "RoomMic-LAN-updater"})
    with urllib.request.urlopen(req, timeout=30) as response:
        if not response.url.startswith("https://"):
            raise ValueError("Expected HTTPS")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Download exceeds limit")
        return data


def latest():
    releases = json.loads(
        download(f"https://api.github.com/repos/{REPO}/releases?per_page=50", 4_000_000)
    )
    versions = []
    for release in releases:
        tag = release["tag_name"]
        if (
            release["draft"]
            or release["prerelease"]
            or not re.fullmatch(PREFIX + VERSION, tag)
        ):
            continue
        archive = asset_name(tag[len(PREFIX) :])
        if {archive, archive + ".sig"} <= {a["name"] for a in release["assets"]}:
            versions.append(tag[len(PREFIX) :])
    return max(versions, key=number, default=None)


def newest():
    """Return the newest published version with a Debian package, pre-releases included.

    This only tells people which release page to open. Automatic updates use
    latest(), which accepts nothing but signed stable releases.
    """
    releases = json.loads(
        download(f"https://api.github.com/repos/{REPO}/releases?per_page=50", 4_000_000)
    )
    package = "roommic" if BUNDLED else "roommic-lan"
    versions = []
    for release in releases:
        tag = release["tag_name"]
        if release["draft"] or not re.fullmatch(PREFIX + VERSION, tag):
            continue
        candidate = tag[len(PREFIX) :]
        if f"{package}_{candidate}_amd64.deb" in {a["name"] for a in release["assets"]}:
            versions.append(candidate)
    return max(versions, key=number, default=None)


def unpack(archive, signature, folder, expected):
    public_key = KEY
    if BUNDLED:
        public_key = folder / "release.pem"
        with zipfile.ZipFile(BASE) as data:
            public_key.write_bytes(data.read("service/release.pem"))
    subprocess.run(
        [
            "openssl",
            "pkeyutl",
            "-verify",
            "-pubin",
            "-inkey",
            public_key,
            "-rawin",
            "-in",
            archive,
            "-sigfile",
            signature,
        ],
        check=True,
    )
    if BUNDLED:
        if version(archive) != expected:
            raise ValueError("Signed binary version mismatch")
        app = folder / "unified"
        app.mkdir()
        binary = archive.rename(app / "roommic")
        binary.chmod(0o700)
        (app / "VERSION").write_text(expected)
        subprocess.run(
            [binary, "terminal", "--help"],
            check=True,
            timeout=10,
            stdout=subprocess.DEVNULL,
        )
        return app
    with tarfile.open(archive, "r:gz") as bundle:
        members = bundle.getmembers()
        if sum(m.size for m in members) > 64 * 1024 * 1024 or any(
            not (m.isdir() or m.isfile())
            or not Path(m.name).parts
            or Path(m.name).parts[0] != "roommic-lan"
            or ".." in Path(m.name).parts
            for m in members
        ):
            raise ValueError("Unexpected archive layout")
        bundle.extractall(folder, filter="data")
    app = folder / "roommic-lan"
    if version(app) != expected:
        raise ValueError("Signed archive version mismatch")
    for file in (
        "lan.py",
        "daemon_state.py",
        "web.py",
        "mic_bridge.py",
        "routes.py",
        "roommic-linux",
        "ui/index.html",
    ):
        if not (app / file).is_file():
            raise ValueError("Incomplete release")
    subprocess.run(
        [app / "roommic-linux", "--help"],
        check=True,
        stdout=subprocess.DEVNULL,
        timeout=10,
    )
    return app


def select(name, folder):
    tmp = STATE / (name + ".next")
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(folder)
    tmp.replace(STATE / name)


def busy():
    # A stopped service stays stopped. An active stream also holds the shared gate.
    status = STATE / "activity"
    return (
        not ctl("is-active", "--quiet", SERVICE, check=False)
        or not status.exists()
        or status.read_text() != "idle"
    )


def restart():
    ctl("restart", SERVICE)
    time.sleep(3)
    ctl("is-active", "--quiet", SERVICE)


def activate(app):
    with gate(exclusive=True) as allowed:
        if not allowed or busy():
            print("Deferred. Receiver is stopped, connected, or recently active.")
            return False
        old = current()
        select("previous", old)
        select("current", app)
        try:
            restart()
        except (OSError, subprocess.SubprocessError):
            print("Startup failed. Restoring previous RoomMic.", file=sys.stderr)
            select("current", old)
            restart()
            raise
        print("Running RoomMic LAN", version(app))
        return True


def update():
    if busy():
        print("Deferred. Service stopped or active room.")
        return
    candidate = latest()
    if not candidate or number(candidate) <= number(version(current())):
        print("No newer signed stable LAN release. Running", version(current()))
        return
    name = asset_name(candidate)
    url = f"https://github.com/{REPO}/releases/download/{PREFIX}{candidate}/{name}"
    with tempfile.TemporaryDirectory(dir=STATE) as tmp:
        folder = Path(tmp)
        archive = folder / name
        signature = folder / (name + ".sig")
        archive.write_bytes(download(url, 32 * 1024 * 1024))
        signature.write_bytes(download(url + ".sig", 1024))
        app = unpack(archive, signature, folder, candidate)
        target = STATE / ("release-" + candidate + "-" + secrets.token_hex(4))
        app.rename(target)
        try:
            activate(target)
        finally:
            keep = {current(), (STATE / "previous").resolve()}
            for old in STATE.glob("release-*-*"):
                if old.is_dir() and not old.is_symlink() and old not in keep:
                    shutil.rmtree(old)


def link():
    ctl("is-active", "--quiet", SERVICE)
    print((STATE / "link").read_text(), end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=[
            "enable",
            "disable",
            "run",
            "link",
            "rotate",
            "status",
            "update",
            "rollback",
            "auto-on",
            "auto-off",
        ],
    )
    parser.add_argument(
        "--auto-update",
        action="store_true",
        help="Enable daily signed updates with enable",
    )
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("Run as your PipeWire user without sudo.")
    initialize()
    if args.action == "run":
        extra = shlex.split(os.getenv("ROOMMIC_OPTIONS", ""))
        if BUNDLED:
            app = current()
            executable = app if app.is_file() else app / "roommic"
            os.execv(executable, ["roommic", "lan", "--service", *extra])
        os.execv(
            "/usr/bin/python3",
            ["python3", "-E", "-s", str(current() / "lan.py"), "--service", *extra],
        )
    elif args.action == "enable":
        ctl("daemon-reload")
        ctl("enable", "--now", SERVICE)
        if args.auto_update:
            ctl("enable", "--now", TIMER)
        link()
    elif args.action == "disable":
        ctl("disable", "--now", TIMER, SERVICE)
    elif args.action == "link":
        link()
    elif args.action == "rotate":
        ctl("restart", SERVICE)
        link()
    elif args.action == "status":
        print("Selected RoomMic LAN", version(current()), flush=True)
        ctl("is-active", SERVICE, check=False)
        ctl("list-timers", TIMER)
    elif args.action in ("auto-on", "auto-off"):
        ctl("enable" if args.action == "auto-on" else "disable", "--now", TIMER)
    else:
        with (STATE / "update.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if args.action == "update":
                update()
            else:
                prev = STATE / "previous"
                if not prev.exists() or number(version(prev.resolve())) < number(
                    version(BASE)
                ):
                    parser.error("No compatible previous build available.")
                if activate(prev.resolve()):
                    ctl("disable", "--now", TIMER)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as exc:
        sys.exit(f"RoomMic service: {exc}")
