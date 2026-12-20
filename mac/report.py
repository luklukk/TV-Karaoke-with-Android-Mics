"""Summarize callback timing for intervals when synthetic PCM reached the queue."""
import statistics
import sys
from math import ceil

with open(sys.argv[1]) as log:
    samples = [dict(field.split('=') for field in line.split()[1:])
               for line in log if ' live=' in line and 'peak=512' in line]
if not samples:
    sys.exit('No synthetic signal received')
for field in ['lead_us','queue_ms']:
    values = sorted(float(row[field]) for row in samples if float(row[field])>=0)
    if values:
        print(field, len(values), 'samples, median',statistics.median(values),
              'p95', values[ceil(.95*len(values))-1])
print(samples[-1])
