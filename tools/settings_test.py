"""Check the optional per-user settings file."""

import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux"))
from lan import saved_settings

defaults = {"bind": "", "sink": "", "quantum": 128, "target": 12, "master": 25}
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "settings.json"
    assert saved_settings(path) == defaults and not path.exists()
    path.write_text('{"target": 10, "sink": "speakers"}')
    assert saved_settings(path) == {**defaults, "target": 10, "sink": "speakers"}
    for invalid in (
        "[]",
        "{",
        '{"port": 1}',
        '{"quantum": 100}',
        '{"target": "12"}',
        '{"target": 81}',
        '{"master": true}',
        '{"sink": 3}',
    ):
        path.write_text(invalid)
        try:
            saved_settings(path)
        except ValueError:
            continue
        raise AssertionError(f"Accepted {invalid}")
print("Settings defaults, partial files and invalid values passed")
