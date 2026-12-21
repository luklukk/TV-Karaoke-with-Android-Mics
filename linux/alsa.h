#pragma once
#include "core.h"
#include <alsa/asoundlib.h>
#include <thread>

namespace roommic {

// The writer owns the PCM handle between start and join. The packet thread
// remains independent even if a device stops accepting frames.
struct AlsaOutput {
    snd_pcm_t* pcm = nullptr;
    std::thread writer;
    std::atomic<bool> running{false};
    std::atomic<int> failure{0};
    std::atomic<int64_t> callback_gap_us{0}, delay_us{-1};
    std::atomic<uint64_t> callbacks{0}, xruns{0};
    unsigned burst_frames = 0, buffer_frames = 0;

    ~AlsaOutput() { stop(); }

    const char* status() const {
        return failure.load() ? "error" : callbacks.load() ? "streaming" : "starting";
    }

    static constexpr unsigned max_period = 4096;
    int configure(unsigned request) {
        snd_pcm_hw_params_t* hw;
        snd_pcm_hw_params_alloca(&hw);
        snd_pcm_sw_params_t* sw;
        snd_pcm_sw_params_alloca(&sw);
        int rc;
        if ((rc = snd_pcm_hw_params_any(pcm, hw)) < 0 ||
            (rc = snd_pcm_hw_params_set_access(pcm, hw, SND_PCM_ACCESS_RW_INTERLEAVED)) < 0 ||
            (rc = snd_pcm_hw_params_set_format(pcm, hw, SND_PCM_FORMAT_S16_LE)) < 0 ||
            (rc = snd_pcm_hw_params_set_channels(pcm, hw, 2)) < 0 ||
            (rc = snd_pcm_hw_params_set_rate(pcm, hw, 48000, 0)) < 0) return rc;

        snd_pcm_uframes_t period = request;
        if ((rc = snd_pcm_hw_params_set_period_size_near(pcm, hw, &period, nullptr)) < 0) return rc;
        snd_pcm_uframes_t buffer = 3 * period;
        if ((rc = snd_pcm_hw_params_set_buffer_size_near(pcm, hw, &buffer)) < 0 ||
            (rc = snd_pcm_hw_params(pcm, hw)) < 0 ||
            (rc = snd_pcm_get_params(pcm, &buffer, &period)) < 0) return rc;
        if (!period || period > max_period || buffer < 2 * period || buffer > 48000) return -EINVAL;
        burst_frames = period;
        buffer_frames = buffer;
        // Start on a whole-period boundary. Refill only when a period fits.
        if ((rc = snd_pcm_sw_params_current(pcm, sw)) < 0 ||
            (rc = snd_pcm_sw_params_set_avail_min(pcm, sw, period)) < 0 ||
            (rc = snd_pcm_sw_params_set_start_threshold(pcm, sw, buffer / period * period)) < 0 ||
            (rc = snd_pcm_sw_params(pcm, sw)) < 0) return rc;
        return snd_pcm_prepare(pcm);
    }

    bool start(ReceiverCore* core, unsigned request, const std::string& sink) {
        const char* device = sink.empty() ? "hw:PCH,0" : sink.c_str();
        int rc = snd_pcm_open(&pcm, device, SND_PCM_STREAM_PLAYBACK, SND_PCM_NONBLOCK);
        if (rc >= 0) rc = configure(request);
        if (rc < 0) {
            fprintf(stderr, "Cannot open/configure ALSA %s at 48000 Hz stereo S16_LE: %s\n",
                    device, snd_strerror(rc));
            return false;
        }
        fprintf(stderr, "ALSA %s 48000 Hz stereo S16_LE period=%u buffer=%u frames\n",
                device, burst_frames, buffer_frames);
        running = true;
        writer = std::thread([this, core] { pump(*core); });
        return true;
    }

    void pump(ReceiverCore& core) {
        float mix[max_period * 2]{};
        int16_t samples[max_period * 2]{};
        unsigned offset = burst_frames;
        unsigned retries = 0;
        int64_t previous = 0;
        while (running.load()) {
            int rc = snd_pcm_wait(pcm, 250);
            if (!running.load()) break;
            if (rc == 0) rc = -ETIMEDOUT;
            if (rc > 0) {
                if (offset == burst_frames) {
                    timespec t{};
                    clock_gettime(CLOCK_MONOTONIC, &t);
                    const int64_t now = int64_t(t.tv_sec) * 1000000 + t.tv_nsec / 1000;
                    if (previous) callback_gap_us = now - previous;
                    previous = now;
                    core.render(mix, burst_frames);
                    for (unsigned i = 0; i < 2 * burst_frames; ++i)
                        samples[i] = int16_t(std::clamp(mix[i], -1.f, 1.f) * 32767.f);
                    offset = 0;
                }
                rc = snd_pcm_writei(pcm, samples + 2 * offset, burst_frames - offset);
                if (rc > 0) {
                    offset += rc;
                    retries = 0;
                    if (offset == burst_frames) {
                        ++callbacks;
                        snd_pcm_sframes_t frames = 0;
                        delay_us = snd_pcm_delay(pcm, &frames) >= 0 && frames >= 0
                            ? frames * 1000000LL / 48000 : -1;
                    }
                    continue;
                }
            }
            if (rc == -EINTR || rc == -EAGAIN) continue;
            if ((rc == -EPIPE || rc == -ESTRPIPE) && ++retries <= 3) {
                if (rc == -EPIPE) ++xruns;
                offset = burst_frames; // discard any stale partial block
                delay_us = -1;
                rc = snd_pcm_prepare(pcm);
                if (rc >= 0) continue;
            }
            failure = rc < 0 ? rc : -EIO;
            break;
        }
    }

    void stop() {
        running = false;
        if (writer.joinable()) writer.join();
        if (pcm) {
            snd_pcm_drop(pcm);
            snd_pcm_close(pcm);
            pcm = nullptr;
        }
    }
};
} // namespace roommic
