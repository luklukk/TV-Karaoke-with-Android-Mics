"""Summarize RoomMic's TV chirp test, including rejected trials."""
import math
import statistics
import sys

for filename in sys.argv[1:]:
    trials = {}
    with open(filename) as log:
        for line in log:
            if line.startswith('chirp '):
                parts = line.split()
                trials[int(parts[1])] = tuple(map(float, parts[3::2]))
    if len(trials.get(0, ())) != 3 or trials[0][1] >= .25:
        print(filename, 'missing or invalid silent control')
        continue
    valid = sorted(d[0]/48 for i,d in trials.items() if i and len(d)==3 and
                   0 < d[0] < 22800 and d[1] >= .25 and d[2] >= 2)
    if not valid:
        print(filename, 'no valid matches')
        continue
    print(filename, 'accepted %d/%d, control %.3f, median %.2f ms, p95 %.2f ms, range %.2f–%.2f ms' %
          (len(valid), len(trials)-1, trials[0][1], statistics.median(valid),
           valid[math.ceil(.95*len(valid))-1], valid[0],valid[-1]))
