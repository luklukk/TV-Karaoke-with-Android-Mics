"""Build portable and Debian archives of RoomMic and its browser panel."""

import argparse
import io
from pathlib import Path
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERSION = "0.3.0"
CONTROL = f"""Package: roommic
Version: {VERSION}
Architecture: amd64
Section: sound
Priority: optional
Maintainer: RoomMic Development <roommic@localhost>
Depends: libc6 (>= 2.38), libstdc++6, libpipewire-0.3-0t64, libssl3t64, python3, pipewire
Suggests: avahi-utils
Description: RoomMic wireless microphone mixer
 Four-channel local network audio receiver for PipeWire with a browser control panel.
"""


def bundle(files):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz", format=tarfile.GNU_FORMAT) as archive:
        for name, (content, mode) in files.items():
            entry = tarfile.TarInfo("./" + name)
            entry.size = len(content)
            entry.mode = mode
            entry.uname = entry.gname = "root"
            archive.addfile(entry, io.BytesIO(content))
    return data.getvalue()


def member(name, data):
    # Debian packages use a standard ar container with short member names.
    header = f"{name+'/':<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n"
    return header.encode() + data + (b"\n" if len(data) % 2 else b"")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=ROOT / ".tools/roommic-linux")
    args = parser.parse_args()
    engine = args.binary.read_bytes()
    if engine[:6] != b"\x7fELF\x02\x01" or engine[18:20] != b"\x3e\x00":
        parser.error("This package requires an x86-64 Linux receiver executable")
    runtime = {
        "ui/" + name: ((HERE / "ui" / name).read_bytes(), 0o644)
        for name in (
            "index.html",
            "mixer.js",
            "mixer.css",
            "qr.js",
            "mic.html",
            "mic.js",
            "mic.css",
            "mic-worklet.js",
            "roommic.svg",
        )
    }
    runtime["web.py"] = ((HERE / "web.py").read_bytes(), 0o644)
    runtime["roommic-linux"] = (engine, 0o755)
    portable = ROOT / "build" / f"roommic-web-{VERSION}-amd64.tar.gz"
    portable.parent.mkdir(exist_ok=True)
    portable.write_bytes(bundle({"roommic-web/" + k: v for k, v in runtime.items()}))
    print(portable)
    files = {
        **{"usr/lib/roommic/" + k: v for k, v in runtime.items()},
        "usr/bin/roommic-gui": (
            b'#!/bin/sh\nexec /usr/bin/python3 /usr/lib/roommic/web.py --open "$@"\n',
            0o755,
        ),
        "usr/share/applications/roommic.desktop": (
            (HERE / "roommic.desktop").read_bytes(),
            0o644,
        ),
        "usr/share/icons/hicolor/scalable/apps/roommic.svg": (
            (HERE / "ui/roommic.svg").read_bytes(),
            0o644,
        ),
    }
    output = ROOT / "build" / f"roommic_{VERSION}_amd64.deb"
    output.parent.mkdir(exist_ok=True)
    output.write_bytes(
        b"!<arch>\n"
        + member("debian-binary", b"2.0\n")
        + member("control.tar.gz", bundle({"control": (CONTROL.encode(), 0o644)}))
        + member("data.tar.gz", bundle(files))
    )
    print(output)


if __name__ == "__main__":
    main()
