"""Integration checks for the installed user units on an ephemeral Ubuntu runner."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

sys.path.insert(0, "/usr/lib/roommic-lan")
import manage
from daemon_state import STATE, gate


def run(*args):
    return subprocess.check_output(args, text=True, timeout=50)


def link():
    return run("roommic-service", "link")


def release(folder, candidate, broken=False):
    # Use an isolated CI key, never the private release key.
    stage = folder / "roommic-lan"
    shutil.copytree(manage.BASE, stage)
    (stage / "VERSION").write_text(candidate)
    if broken:
        (stage / "lan.py").write_text("raise SystemExit(1)")
    archive = folder / "release.tar.gz"
    signature = folder / "release.tar.gz.sig"
    with tarfile.open(archive, "w:gz") as bundle:
        bundle.add(stage, arcname="roommic-lan")
    run(
        "openssl",
        "pkeyutl",
        "-sign",
        "-inkey",
        key,
        "-rawin",
        "-in",
        archive,
        "-out",
        signature,
    )
    name = f"roommic-lan-{candidate}-amd64.tar.gz"
    record = dict(
        tag_name="lan-v" + candidate,
        draft=False,
        prerelease=False,
        assets=[dict(name=name), dict(name=name + ".sig")],
    )

    def download(url, limit):
        if url.endswith(".sig"):
            return signature.read_bytes()
        if url.endswith(".tar.gz"):
            return archive.read_bytes()
        return json.dumps(
            [record, {**record, "tag_name": "lan-v90.0.0", "prerelease": True}]
        ).encode()

    manage.download = download
    return signature


assert not os.geteuid() == 0
assert "yes" in run(
    "loginctl", "show-user", str(os.geteuid()), "-p", "Linger", "--value"
)
start = run("roommic-service", "enable")
assert link() == start
assert (STATE / "link").stat().st_mode & 0o077 == 0
assert run("systemctl", "--user", "is-enabled", manage.SERVICE).strip() == "enabled"
run("systemctl", "--user", "restart", manage.SERVICE)
assert link().split("#")[0] == start.split("#")[0], "Address or certificate changed"
assert start.split("#")[-1].strip() not in run(
    "journalctl", "--user", "-u", manage.SERVICE, "--no-pager"
)
assert run("roommic-service", "rotate") != start
run("roommic-service", "auto-on")
assert run("systemctl", "--user", "is-active", manage.TIMER).strip() == "active"
run("roommic-service", "auto-off")
print("Service start, restart, stable address, new code and timer passed", flush=True)
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    key = root / "test.key"
    manage.KEY = root / "test.pem"
    run("openssl", "genpkey", "-algorithm", "ED25519", "-out", key)
    run("openssl", "pkey", "-in", key, "-pubout", "-out", manage.KEY)
    base = manage.version(manage.BASE)
    signature = release(root / "upgrade", "80.0.0")
    signed = signature.read_bytes()
    signature.write_bytes(b"bad")
    try:
        manage.update()
        raise AssertionError("Unsigned build accepted")
    except subprocess.CalledProcessError:
        assert manage.version(manage.current()) == base
    signature.write_bytes(signed)
    with gate() as allowed:
        assert allowed
        manage.update()
        assert manage.version(manage.current()) == base
    manage.update()
    assert manage.version(manage.current()) == "80.0.0"
    assert link()
    run("roommic-service", "rollback")
    assert manage.version(manage.current()) == base
    release(root / "failed", "81.0.0", broken=True)
    try:
        manage.update()
        raise AssertionError("Bad startup not detected")
    except subprocess.CalledProcessError:
        assert manage.version(manage.current()) == base and link()
print(
    "Rejected invalid signature, deferred busy update, applied signed upgrade, rolled back on demand and on failed startup"
)
run("/usr/bin/python3", "tools/lan_restart_test.py")
run("roommic-service", "disable")
