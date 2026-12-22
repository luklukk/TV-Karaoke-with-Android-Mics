"""Isolated boot and restart checks. No Docker daemon or audio hardware required."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux"))
import lan

with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True):
    path = Path(folder) / "roommic.json"
    defaults = dict(bind="", sink="", quantum=128, target=12, master=25)
    with patch.dict(os.environ, ROOMMIC_TARGET="8"):
        assert lan.docker_defaults(path)["target"] == 8
    assert json.loads(path.read_text()) == defaults
    assert lan.docker_defaults(path) == defaults
    with patch.object(lan, "AUDIO_BACKEND", "alsa"):
        assert lan.docker_defaults(path)["sink"] == "hw:0,0"
    custom = '{"target": 18, "master": 15}'
    path.write_text(custom)
    assert lan.docker_defaults(path) == dict(defaults, target=18, master=15)
    assert path.read_text() == custom
    for bad in ["", "[]", '{"master":101}', '{"quantum":7}', '{"typo":42}']:
        path.write_text(bad)
        try:
            lan.docker_defaults(path)
        except ValueError:
            pass
        else:
            raise AssertionError(bad)
        assert path.read_text() == bad
    path.unlink()
    assert lan.docker_defaults(path) == defaults
print("Boot defaults, overrides, preservation, validation and recreation passed")
