"""Report direct playback links only. Never return raw graph or media titles."""

import json
import os
import re
import subprocess
import sys


def summarize(graph):
    sinks, streams, links = {}, {}, set()
    for obj in graph:
        info = obj.get("info") or {}
        props = info.get("props", {})
        if obj["type"].endswith(":Link") and info.get("state") == "active":
            links.add((info["output-node-id"], info["input-node-id"]))
        if not obj["type"].endswith(":Node"):
            continue
        name = str(props.get("node.name", ""))
        if props.get("media.class") == "Audio/Sink":
            label = str(props.get("node.description") or name)
            sinks[obj["id"]] = {
                "id": obj["id"],
                "name": name[:200],
                "label": label[:120],
                "dummy": name == "auto_null" or label.lower() == "dummy output",
                "clients": [],
            }
        elif props.get("media.class") == "Stream/Output/Audio":
            app = str(props.get("application.name") or name).lower()
            if name == "roommic-receiver":
                streams[obj["id"]] = "RoomMic"
            elif any(
                x in app for x in ("chromium", "chrome", "brave", "firefox", "msedge")
            ):
                streams[obj["id"]] = "Browser"
            else:
                streams[obj["id"]] = "Other playback"
    for source, sink in sorted(links):
        if sink in sinks and source in streams:
            clients = sinks[sink]["clients"]
            if streams[source] not in clients:
                clients.append(streams[source])
    outputs = list(sinks.values())
    message = ""
    if not outputs or all(s["dummy"] for s in outputs):
        message = "No usable output. Check wpctl status and WirePlumber on the host."
    elif any(s["dummy"] and s["clients"] for s in outputs):
        message = (
            "Playback is routed to Dummy Output. Select the analog output on the host."
        )
    elif any("RoomMic" in s["clients"] and "Browser" in s["clients"] for s in outputs):
        message = "RoomMic and a browser share an active output."
    elif any("RoomMic" in s["clients"] for s in outputs) and any(
        "Browser" in s["clients"] for s in outputs
    ):
        message = "Different outputs. Move the browser and RoomMic to the same device on the host."
    else:
        message = "Start the room and play a song, then check again. Only direct active links are shown."
    return {"outputs": outputs, "message": message}


def parse_graph(raw):
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Older pw-dump versions can emit malformed metadata. Decode only
        # top-level nodes and links, leaving unrelated objects untouched.
        text = raw.decode()
        decoder = json.JSONDecoder()
        result = []
        for match in re.finditer(r'(?m)^  (\{(?=\s*"id":\s*\d+,\s*"type":\s*"PipeWire:Interface:(?:Node|Link)"))', text):
            try:
                obj, _ = decoder.raw_decode(text, match.start(1))
            except json.JSONDecodeError:
                # Only the properties section is needed from a node. Some
                # servers emit non-JSON parameter values after the properties.
                params = text.index('\n      "params":', match.start(1))
                prefix = text[match.start(1):params].rstrip().removesuffix(",")
                obj = json.loads(prefix + "}}")
            result.append(obj)
        return result


def read_routes():
    try:
        raw = subprocess.check_output(
            ["pw-dump"],
            stderr=None if __name__ == "__main__" else subprocess.DEVNULL,
            timeout=3,
        )
        return summarize(parse_graph(raw))
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        if __name__ == "__main__":
            print(f"PipeWire query failed: {exc}", file=sys.stderr)
        return {
            "outputs": [],
            "message": "Cannot query PipeWire. Check the host user socket and recreate the container.",
        }


if __name__ == "__main__":
    if os.getenv("ROOMMIC_AUDIO") != "pipewire":
        sys.exit("This container uses direct ALSA. Select ROOMMIC_AUDIO=pipewire.")
    data = read_routes()
    print(data["message"])
    for device in data["outputs"]:
        print(
            device["id"], device["label"], device["name"], ", ".join(device["clients"])
        )
    if not any(not s["dummy"] for s in data["outputs"]):
        sys.exit(1)
