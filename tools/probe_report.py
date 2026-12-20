"""Summarize the last LocalBench run from adb logcat -d -v raw -s RoomMicBench:I."""
import collections
import math
import re
import statistics
import sys

def report(path):
    groups = collections.defaultdict(list)
    stats = {}
    controls = {}
    with open(path) as log:
        for line in log:
            if line.startswith('routes '):
                groups.clear()
                stats.clear()
                controls.clear()
            elif line.startswith('probe '):
                fields = line.split()
                name = fields[1]
                trial = int(fields[2])
                values = tuple(map(float, fields[4::2]))
                if trial == 0:
                    controls[name] = values
                else:
                    groups[name].append(values)
            elif ' IN ' in line and ' | OUT ' in line:
                stats[line.split()[0]] = line.strip()
    print('config accepted/total median p95 min max (ms) minScore controlScore xrunsIn/Out empty full skipped')
    for name, data in groups.items():
        control = controls[name]
        if len(control) != 3 or control[1] >= .25:
            print(name, 'invalid control')
            continue
        good = [(f/48,s) for d in data if len(d)==3 for f,s,r in [d]
                if 0 < f < 6000 and s >= .25 and r >= 2]
        if not good:
            print(name, 'no valid matches')
            continue
        delays = sorted(v for v,_ in good)
        n = len(good)
        row = stats.get(name, '')
        counts = re.findall(r'(?:xruns|empty|full|skipped) (\d+)', row)
        print(name, f'{n}/{len(data)}', *[round(v,3) for v in (
            statistics.median(delays), delays[math.ceil(.95*n)-1],
            delays[0], delays[-1], min(s for _,s in good), control[1])], *counts)

if __name__ == '__main__':
    report(sys.argv[1])
