"""Build a self-contained Debian archive of RoomMic and its launcher, without root."""
import argparse
import io
from pathlib import Path
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERSION = "0.2.0"
CONTROL = f"""Package: roommic
Version: {VERSION}
Architecture: amd64
Section: sound
Priority: optional
Maintainer: RoomMic Development <roommic@localhost>
Depends: libc6 (>= 2.38), libstdc++6, libpipewire-0.3-0t64, libssl3t64, python3, python3-pyqt6, pipewire
Recommends: avahi-utils
Description: RoomMic wireless microphone mixer
 Four-channel local network audio receiver for PipeWire with a Qt control panel.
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
    files = {
        "usr/lib/roommic/roommic-linux": (engine, 0o755),
        "usr/lib/roommic/gui.py": ((HERE / "gui.py").read_bytes(), 0o644),
        "usr/bin/roommic-gui": (b'#!/bin/sh\nexec /usr/bin/python3 /usr/lib/roommic/gui.py "$@"\n', 0o755),
        "usr/share/applications/roommic.desktop": ((HERE / "roommic.desktop").read_bytes(), 0o644),
        "usr/share/icons/hicolor/scalable/apps/roommic.svg": ((HERE / "roommic.svg").read_bytes(), 0o644),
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
