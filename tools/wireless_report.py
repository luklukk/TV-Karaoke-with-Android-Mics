"""Report periodically sampled RoomMicWiFi log fields. RTT samples can repeat."""
from pathlib import Path
import math
import re
import statistics
import sys


def report(prefix):
    rx = Path(prefix+'-receiver.log').read_text().splitlines()
    source = max(('muted', 'synthetic'), key=lambda s: Path(prefix+'-'+s+'.log').stat().st_mtime if Path(prefix+'-'+s+'.log').exists() else 0)
    tx = Path(prefix+'-'+source+'.log').read_text().splitlines()
    active = [s for s in rx if 'ms PCM' in s]
    print(prefix, rx[:2], len(active), 'receiver snapshots with recent packets')
    for name, lines, pattern in [
        ('sampled receipt RTT', tx, r'RTT ([\d.]+)'),
        ('input estimate', tx, r'Endpoint estimate ([\d.]+)'),
        ('HDMI estimate', active, r'Endpoint estimate ([\d.]+)'),
        ('queue', active, r'#1 queue ([\d.]+)'),
        ('jitter', active, r'PCM ([\d.]+) ms jitter')
    ]:
        values = sorted(float(m[1]) for s in lines if (m := re.search(pattern, s)))
        if values:
            print(name, 'ms median/p95/max', round(statistics.median(values),2),
                  values[math.ceil(.95*len(values))-1], values[-1])
    if active:
        print(re.sub(r'/\d+\.\d+\.\d+\.\d+:\d+ ', '', active[-1]))
    print(tx[-1])


if __name__ == '__main__':
    for stem in sys.argv[1:]:
        report(stem)
