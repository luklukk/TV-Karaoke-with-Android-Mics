"""Test the unified update format using a disposable trust key and release feed."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

binary = Path("/usr/bin/roommic")
sys.path.insert(0, str(binary))
import manage

assert manage.BUNDLED


def repack(path, version, key):
    with ZipFile(binary) as source:
        start = min(item.header_offset for item in source.infolist())
        path.write_bytes(binary.read_bytes()[:start])
        with ZipFile(path, "a") as out:
            for name in source.namelist():
                if name not in ("VERSION", "service/release.pem"):
                    out.writestr(name, source.read(name))
            out.writestr("VERSION", version)
            out.writestr("service/release.pem", key)


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    private = root / "key"
    subprocess.run(
        ["openssl", "genpkey", "-algorithm", "ED25519", "-out", private], check=True
    )
    public = subprocess.check_output(["openssl", "pkey", "-in", private, "-pubout"])
    candidate = root / "upgrade"
    base = root / "base"
    repack(base, manage.version(binary), public)
    repack(candidate, "80.0.0", public)
    sig = root / "signature"
    subprocess.run(
        [
            "openssl",
            "pkeyutl",
            "-sign",
            "-inkey",
            private,
            "-rawin",
            "-in",
            candidate,
            "-out",
            sig,
        ],
        check=True,
    )
    name = "roommic-80.0.0-linux-amd64"
    assets = [{"name": name}, {"name": name + ".sig"}]
    feed = [
        {
            "tag_name": "roommic-v80.0.0",
            "assets": assets,
            "draft": False,
            "prerelease": False,
        }
    ]

    def download(url, limit):
        if url.endswith(".sig"):
            return sig.read_bytes()
        if url.endswith(name):
            return candidate.read_bytes()
        return json.dumps(feed).encode()

    manage.BASE = base
    manage.download = download
    assert manage.latest() == "80.0.0"
    # The update button shows unsigned pre-releases. Automatic updates never do.
    def listed(version, **extra):
        package = [{"name": f"roommic_{version}_amd64.deb"}]
        return {"tag_name": "roommic-v" + version, "assets": package,
                "draft": False, "prerelease": True, **extra}

    feed += [listed("80.0.9"), listed("80.0.10"), listed("81.0.0", draft=True),
             listed("82.0.0", assets=[]), listed("83.0.0", tag_name="lan-v83.0.0")]
    assert manage.newest() == "80.0.10"
    assert manage.latest() == "80.0.0"
    # Exercise actual signature verification and executable staging without
    # changing which release runs on the CI service.
    folder = root / "stage"
    folder.mkdir()
    fake = folder / "bad"
    fake.write_bytes(b"unsigned")
    try:
        manage.unpack(fake, sig, folder, "80.0.0")
        raise AssertionError("Unexpected acceptance of mismatched signature")
    except subprocess.CalledProcessError:
        pass
    app = manage.unpack(candidate, sig, folder, "80.0.0")
    assert manage.version(app) == "80.0.0"
    subprocess.run([app / "roommic", "lan", "--help"], check=True)
    print("Verified single-executable update discovery, rejection and staging")
