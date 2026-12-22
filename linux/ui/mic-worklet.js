"use strict";
// Real-time AudioWorklet capture processor: resamples to 48 kHz if needed,
// applies gain/mute safely, and emits fixed 96-frame (2 ms) PCM16 chunks.
class RoomMicCaptureProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const cfg = options?.processorOptions || {};
    this.chunkFrames = cfg.frames || 96;
    this.muted = true;
    this.gain = 1.0;
    this.step = sampleRate / 48000;
    this.phase = 0;
    this.prev = 0;
    this.out = new Int16Array(this.chunkFrames);
    this.fill = 0;
    this.limit = 1;
    this.inputFull = false;
    this.meterPeak = 0;
    this.meterSamples = 0;

    this.port.onmessage = (ev) => {
      const d = ev.data || {};
      if (typeof d.muted === "boolean") this.muted = d.muted;
      if (typeof d.gain === "number") this.gain = Math.max(0, Math.min(2.5, d.gain));
    };
  }

  emitSample(sample) {
    // Boost into a limiter (instant attack, 150 ms release) so a loud note is held,
    // not chopped. Matches Limiter in vocal.h.
    const scaled = this.muted ? 0 : sample * this.gain;
    const level = Math.abs(scaled);
    this.limit = Math.min(level > 0.95 ? 0.95 / level : 1, this.limit + (1 - this.limit) * 0.00014);
    const pcm = Math.round(scaled * this.limit * 32767);
    // No gain setting fixes a full phone input. Only then ask for more distance.
    if (Math.abs(sample) >= 0.9997) this.inputFull = true;
    const abs = Math.abs(pcm);
    if (abs > this.meterPeak) this.meterPeak = abs;
    this.meterSamples++;

    this.out[this.fill++] = pcm;
    if (this.fill >= this.chunkFrames) {
      const buf = this.out.buffer;
      this.port.postMessage({ type: "pcm", buf }, [buf]);
      this.out = new Int16Array(this.chunkFrames);
      this.fill = 0;
    }
    if (this.meterSamples >= 1920) {
      // ~25 Hz meter updates to drive the neon mic glow
      this.port.postMessage({
        type: "meter",
        peak: this.meterPeak,
        clip: !this.muted && this.inputFull,
      });
      this.inputFull = false;
      this.meterPeak = 0;
      this.meterSamples = 0;
    }
  }

  process(inputs) {
    const ch = inputs[0]?.[0];
    if (!ch || ch.length === 0) return true;
    const n = ch.length;
    if (Math.abs(this.step - 1) < 1e-6) {
      for (let i = 0; i < n; i++) this.emitSample(ch[i]);
    } else {
      // Linear interpolation from hardware rate (e.g. 44.1 kHz) to 48 kHz
      let pos = this.phase;
      while (pos < n) {
        const i0 = Math.floor(pos);
        const frac = pos - i0;
        const s0 = i0 < 0 ? this.prev : ch[i0];
        const s1 = i0 + 1 < n ? ch[i0 + 1] : ch[n - 1];
        this.emitSample(s0 + (s1 - s0) * frac);
        pos += this.step;
      }
      this.prev = ch[n - 1];
      this.phase = pos - n;
    }
    return true;
  }
}

registerProcessor("roommic-capture", RoomMicCaptureProcessor);
