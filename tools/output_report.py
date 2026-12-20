"""Summarize RoomMicOut timestamp estimates from a silent hardware sweep."""
import re
import statistics
import sys

with open(sys.argv[1]) as log:
    for line in log:
        if not line.startswith("ex="):
            continue
        match = re.search(r" ms=([0-9.,-]+) xruns=(.*)", line)
        if match is None:
            print(line.strip())
            continue
        values = [float(x) for x in match[1].split(',') if x]
        print(line[:match.start()], "xruns="+match[2], "n="+str(len(values)),
              "median_ms=%.2f" % statistics.median(values) if values else "unavailable")
