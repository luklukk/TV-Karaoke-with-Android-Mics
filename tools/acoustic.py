"""Create a chirp and compare two channels recorded on the same sample clock."""
import argparse
import math
import struct
import wave

RATE = 48000
N = 1440


def chirp():
    # 30 ms, 650 to 4450 Hz, tapered to reduce clicks.
    return [int(3200 * math.sin(math.pi*i/N)**2 *
                math.sin(2*math.pi*(650 + 1900*i/N)*i/RATE)) for i in range(N)]


def generate(path):
    data = [0]*RATE + chirp() + [0]*(2*RATE-N)
    with wave.open(path, 'wb') as out:
        out.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        out.writeframes(struct.pack('<%dh' % len(data), *data))


def locate(samples):
    ref = chirp()
    if len(samples) < N or max(map(abs, samples)) == 0:
        raise ValueError('Signal missing or too short')
    if max(map(abs, samples)) >= 32767:
        raise ValueError('Clipping detected. Reduce recording gain.')
    # Coarse matched filter, then sample-accurate refinement near strongest peak.
    def dot(i, stride):
        return abs(sum(a*b for a, b in zip(ref[::stride], samples[i:i+N:stride])))
    end = len(samples)-N+1
    coarse = max(range(0, end, 4), key=lambda i: dot(i, 4))
    best = max(range(max(0, coarse-24), min(end, coarse+25)), key=lambda i: dot(i, 1))
    energy = sum(x*x for x in samples[best:best+N]) * sum(x*x for x in ref)
    return best, dot(best, 1) / math.sqrt(max(1, energy))


def measure(path, distance):
    with wave.open(path, 'rb') as recording:
        if recording.getparams()[:3] != (2, 2, RATE):
            raise ValueError('Use a stereo PCM16 48 kHz recording')
        n = recording.getnframes()
        if n > 10*RATE:
            raise ValueError('Trim to a single trial under 10 seconds')
        data = struct.unpack('<%dh' % (2*n), recording.readframes(n))
    left, a = locate(data[::2])
    right, b = locate(data[1::2])
    lag = (right-left)*1000/RATE
    print(f'Peak positions {left}, {right} frames. Match scores {a:.3f}, {b:.3f}.')
    print(f'Recorded peak difference {lag:.3f} ms.')
    if min(a, b) < 0.25 or lag <= 0:
        raise ValueError('Inconclusive. Inspect the waveform and isolate the two microphones.')
    print(f'Candidate mic-to-speaker delay {lag-distance*1000/343:.3f} ms.')
    print('Reject if the muted control also produces a peak or direct bleed dominates.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['generate', 'measure', 'selftest'])
    parser.add_argument('path', nargs='?', default='chirp.wav')
    parser.add_argument('--speaker-m', type=float, default=0,
                        help='Speaker to right recording mic, metres')
    args = parser.parse_args()
    if args.action == 'generate':
        generate(args.path)
    elif args.action == 'measure':
        measure(args.path, args.speaker_m)
    else:
        a = [0]*2011 + chirp() + [0]*100
        b = [0]*1163 + [-v//2 for v in a]
        assert locate(b)[0]-locate(a)[0] == 1163
        print('Synthetic correlation check passed')
