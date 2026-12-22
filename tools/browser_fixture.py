"""Serve an isolated mixer with simulated channel stats and no hardware access."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux"))
import lan

host = "127.0.0.1"
context, _ = lan.tls_context(host)
with lan.LanMixer(host, 0, [".tools/panel-fixture"], context, on_demand=True) as server:
    # The desktop window opens the room in the real app.
    server.start_room().clients.add("desktop")
    print(server.origin + "/mic#K7P-4M9", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
