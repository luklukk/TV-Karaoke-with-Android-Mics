"""Classify host audio graph snapshots without exposing track titles."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux/docker"))
from routes import parse_graph, summarize


def node(i, name, kind="Audio/Sink"):
    return {
        "id": i,
        "type": "PipeWire:Interface:Node",
        "info": {
            "props": {
                "node.name": name,
                "media.class": kind,
                "media.name": "private track",
            }
        },
    }


def link(a, b, state="active"):
    return {
        "id": 100 + a + b,
        "type": "PipeWire:Interface:Link",
        "info": {"output-node-id": a, "input-node-id": b, "state": state},
    }


assert "No usable" in summarize([node(1, "auto_null")])["message"]
graph = [
    node(1, "analog"),
    node(2, "hdmi"),
    node(3, "auto_null"),
    node(4, "roommic-receiver", "Stream/Output/Audio"),
    node(5, "Chromium", "Stream/Output/Audio"),
    link(4, 1),
    link(4, 1),
]
broken = json.dumps(graph + [{"id": 99, "type": "Metadata"}], indent=2).replace('"Metadata"', '"Metadata",')
assert parse_graph(broken.encode()) == graph
assert "Dummy Output" in summarize(graph + [link(5, 3)])["message"]
assert "Different outputs" in summarize(graph + [link(5, 2)])["message"]
assert "share an active" not in summarize(graph + [link(5, 1, "paused")])["message"]
data = summarize(graph + [link(5, 1)])
assert "share an active" in data["message"]
assert data["outputs"][0]["clients"] == ["RoomMic", "Browser"]
assert "private track" not in str(data)
print("Matching, split, inactive and dummy playback route diagnostics passed")
