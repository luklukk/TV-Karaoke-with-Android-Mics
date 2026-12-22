"""Append an importable Python zip to the native ELF. No runtime extraction."""

from pathlib import Path
import json
import shutil
import sys
import zipfile

src = Path(__file__).resolve().parent
version = json.loads((src / "tauri/tauri.conf.json").read_text())["version"]
target = Path(sys.argv[2])
shutil.copyfile(sys.argv[1], target)
with zipfile.ZipFile(target, "a", compression=zipfile.ZIP_DEFLATED) as output:
    output.writestr("VERSION", version)
    output.write(src / "bundle_main.py", "__main__.py")
    for file in (
        "lan.py",
        "web.py",
        "mic_bridge.py",
        "routes.py",
        "roles.py",
        "local_panel.py",
        "daemon_state.py",
        "manage.py",
        "service/release.pem",
        "ui/index.html",
        "ui/mixer.js",
        "ui/mixer.css",
        "ui/qr.js",
        "ui/mic.html",
        "ui/mic.js",
        "ui/mic-art.js",
        "ui/themes/mic-themes.json",
        "ui/mic.css",
        "ui/boss.js",
        "ui/boss.css",
        "ui/mic-worklet.js",
        "ui/roommic.svg",
    ):
        output.write(src / file, file)
target.chmod(0o755)
