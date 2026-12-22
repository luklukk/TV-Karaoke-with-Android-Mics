#pragma once
#include "../app/src/main/cpp/queue.h"
#include "../app/src/main/cpp/vocal.h"
#include "voices.h"
#include <openssl/evp.h>
#include <openssl/rand.h>
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <string>

namespace roommic {

inline constexpr uint16_t kPort = 41748;
inline constexpr size_t kHeaderBytes = 20;
inline constexpr size_t kTagBytes = 16;
inline constexpr size_t kMaxChannels = 4;
inline constexpr size_t kMaxPacketFrames = 480;
inline constexpr size_t kMaxRetired = 1024;
inline constexpr float kCeiling = 0.89f; // -1 dBFS
inline constexpr int64_t kIdleReplaceNs = 3'000'000'000LL;
inline constexpr int64_t kRejoinNs = 250'000'000LL;
inline constexpr int64_t kActiveDisplayNs = 1'500'000'000LL;

inline bool is_private_ipv4(uint32_t host_ip) {
    const uint8_t a = (host_ip >> 24) & 0xff;
    const uint8_t b = (host_ip >> 16) & 0xff;
    return a == 10 || (a == 192 && b == 168) || (a == 172 && b >= 16 && b <= 31);
}

inline bool is_valid_frame_count(int frames) {
    return frames == 48 || frames == 96 || frames == 120 || frames == 240 || frames == 480;
}

inline uint32_t read_be32(const uint8_t* p) {
    return (uint32_t(p[0]) << 24) | (uint32_t(p[1]) << 16) |
           (uint32_t(p[2]) << 8) | uint32_t(p[3]);
}

inline uint64_t read_be64(const uint8_t* p) {
    return (uint64_t(read_be32(p)) << 32) | uint64_t(read_be32(p + 4));
}

inline constexpr char kCodeAlphabet[33] = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ";
inline constexpr char kKeySalt[] = "roommic-v1";
inline constexpr int kKeyIterations = 10000;

inline bool parse_hex_key(const char* hex, uint8_t out[16]) {
    size_t n = 0;
    uint8_t hi = 0;
    bool have_hi = false;
    for (const char* p = hex; *p; ++p) {
        if (*p == ' ' || *p == '-' || *p == ':') continue;
        uint8_t v = 0;
        if (*p >= '0' && *p <= '9') v = uint8_t(*p - '0');
        else if (*p >= 'a' && *p <= 'f') v = uint8_t(*p - 'a' + 10);
        else if (*p >= 'A' && *p <= 'F') v = uint8_t(*p - 'A' + 10);
        else return false;
        if (!have_hi) {
            hi = v;
            have_hi = true;
        } else {
            if (n >= 16) return false;
            out[n++] = uint8_t((hi << 4) | v);
            have_hi = false;
        }
    }
    return n == 16 && !have_hi;
}

// Accepts either a legacy 32-hex key (raw 128-bit) or a short 4-20 char room code
// (spaces/dashes ignored, case-insensitive) stretched via PBKDF2-HMAC-SHA256.
inline bool derive_room_key(const char* input, uint8_t out[16]) {
    if (!input) return false;
    std::string clean;
    clean.reserve(32);
    bool all_hex = true;
    for (const char* p = input; *p; ++p) {
        const unsigned char ch = static_cast<unsigned char>(*p);
        if (ch == ' ' || ch == '-' || ch == ':' || ch == '\t' || ch == '\r' || ch == '\n') continue;
        char c = char(ch);
        if (c >= 'a' && c <= 'z') c = char(c - 'a' + 'A');
        const bool is_digit = (c >= '0' && c <= '9');
        const bool is_upper = (c >= 'A' && c <= 'Z');
        if (!is_digit && !is_upper) return false;
        if (!is_digit && !(c >= 'A' && c <= 'F')) all_hex = false;
        clean.push_back(c);
        if (clean.size() > 32) return false;
    }
    if (clean.size() == 32 && all_hex) {
        return parse_hex_key(clean.c_str(), out);
    }
    if (clean.size() < 4 || clean.size() > 20) return false;
    return PKCS5_PBKDF2_HMAC(
               clean.data(), int(clean.size()),
               reinterpret_cast<const unsigned char*>(kKeySalt), int(sizeof(kKeySalt) - 1),
               kKeyIterations, EVP_sha256(), 16, out) == 1;
}

inline bool generate_room_code(std::string& out) {
    uint8_t rnd[6]{};
    if (RAND_bytes(rnd, sizeof(rnd)) != 1) return false;
    out.resize(7);
    for (int i = 0; i < 3; ++i) out[size_t(i)] = kCodeAlphabet[rnd[i] & 31];
    out[3] = '-';
    for (int i = 0; i < 3; ++i) out[size_t(4 + i)] = kCodeAlphabet[rnd[3 + i] & 31];
    return true;
}

struct ChannelSlot {
    Queue queue;
    // The packet thread publishes a new epoch on slot reuse. Only the audio
    // consumer updates the reserve, which is measured in 48 kHz frames.
    std::atomic<unsigned> epoch{0}, boundary{0}, effective{0};
    unsigned initial_empty = 0, initial_full = 0, initial_skipped = 0;
    unsigned seen_epoch = 0, base = 0, reserve = 0, stable = 0;

    void mix(float* mono, unsigned n, unsigned floor, bool adaptive) {
        const unsigned current = epoch.load();
        const unsigned start = boundary.load();
        const unsigned end = queue.write.load();
        // Skip a callback during reassignment. Never consume the next singer
        // using the previous singer's window or rewind the consumer cursor.
        if ((current & 1u) || epoch.load() != current) return;
        if (seen_epoch != current) queue.restartAt(start);
        if (seen_epoch != current || base != floor || !adaptive) {
            reserve = stable = 0;
            base = floor;
            seen_epoch = current;
        }
        const unsigned target = std::max(n, floor + reserve);
        effective.store(target);
        const unsigned before = queue.starve.load();
        queue.mixUntil(mono, n, target, true, end);
        if (!adaptive) return;
        if (queue.starve.load() != before) {
            // Re-prime only after a real starvation. Never chase an entire
            // Wi-Fi outage. Each singer has an independent 8 ms ceiling.
            reserve = std::min({reserve + 96u, 384u, 80u * 48 - floor});
            stable = 0;
        } else if (queue.playing && reserve) {
            stable += n;
            if (stable >= 3 * 48000) {
                reserve -= std::min(reserve, 48u);
                stable = 0;
            }
        }
    }

    bool occupied = false;
    uint64_t stream_id = 0;
    uint32_t source_ip = 0;   // host byte order
    uint16_t source_port = 0; // host byte order
    uint32_t phone_ip = 0;    // the phone itself, also when the browser bridge relays it
    int frames = 0;
    uint32_t expected = 0;
    uint64_t received = 0;
    uint64_t missing = 0;
    uint64_t late = 0;
    int64_t last_ns = 0;
    double jitter_ms = 0.0;

    bool has_held = false;
    int64_t held_at_ns = 0;
    int16_t held_pcm[kMaxPacketFrames]{};
    int16_t silence[kMaxPacketFrames]{};

    // The queue carries the untouched mic, or silence while muted. The fader comes
    // after leveling and effects so it sets loudness instead of compression.
    std::atomic<float> gain{0.75f};
    std::atomic<bool> muted{false};
    Vocal vocal;
    unsigned voice_epoch = 0;
    float fader = 0;

    void add_voice(float* mono, unsigned n, unsigned floor, bool adaptive) {
        if (!epoch.load()) return;
        float voice[4096]{};
        mix(voice, n, floor, adaptive);
        if (voice_epoch != seen_epoch) {
            voice_epoch = seen_epoch;
            vocal.reset();
            fader = 0;
        }
        vocal.process(voice, n);
        const float goal = muted.load() ? 0.0f : gain.load();
        for (unsigned i = 0; i < n; ++i) {
            fader += std::clamp(goal - fader, -0.005f, 0.005f);
            mono[i] += voice[i] * fader;
        }
    }

    void assign(uint64_t id, uint32_t ip, uint16_t port, int frame_count, uint32_t first_seq,
                uint32_t phone = 0) {
        ++epoch;
        boundary.store(queue.write.load());
        queue.peak.store(0);
        gain.store(0.75f);
        muted.store(false);
        queue.level.store(1.0f);
        initial_empty = queue.starve.load();
        initial_full = queue.overflow.load();
        initial_skipped = queue.skipped.load();
        ++epoch;
        occupied = true;
        stream_id = id;
        source_ip = ip;
        source_port = port;
        phone_ip = phone ? phone : ip;
        frames = frame_count;
        expected = first_seq;
        received = 0;
        missing = 0;
        late = 0;
        last_ns = 0;
        jitter_ms = 0.0;
        has_held = false;
        held_at_ns = 0;
    }

    void flush_held() {
        if (!has_held) return;
        queue.push(silence, frames, 1.0f);
        missing++;
        queue.push(held_pcm, frames, 1.0f);
        expected += 2;
        has_held = false;
    }

    void flush_if_expired(int64_t now_ns) {
        if (occupied && has_held && now_ns - held_at_ns > int64_t(frames) * 21000LL) {
            flush_held();
        }
    }

    bool accept(uint32_t seq, const int16_t* samples, int64_t now_ns) {
        if (seq < expected || (has_held && seq == expected + 1)) {
            late++;
            return false;
        }
        if (last_ns != 0) {
            const double dt_ms = double(now_ns - last_ns) / 1e6;
            const double nominal_ms = double(frames) / 48.0;
            jitter_ms += (std::abs(dt_ms - nominal_ms) - jitter_ms) / 16.0;
        }
        last_ns = now_ns;
        received++;

        if (has_held && seq > expected) {
            flush_held();
        }
        if (seq == expected + 1) {
            std::memcpy(held_pcm, samples, size_t(frames) * sizeof(int16_t));
            has_held = true;
            held_at_ns = now_ns;
            return true;
        }
        if (seq > expected) {
            const uint32_t gap = seq - expected;
            missing += gap;
            const uint32_t fill = std::min<uint32_t>(2, gap);
            for (uint32_t i = 0; i < fill; ++i) {
                queue.push(silence, frames, 1.0f);
            }
        }
        queue.push(samples, frames, 1.0f);
        expected = seq + 1;
        if (has_held) {
            queue.push(held_pcm, frames, 1.0f);
            expected++;
            has_held = false;
        }
        return true;
    }

    double gap_percent() const {
        const uint64_t total = received + missing;
        return total ? (100.0 * double(missing) / double(total)) : 0.0;
    }

    bool is_recent(int64_t now_ns) const {
        return occupied && last_ns != 0 && (now_ns - last_ns) <= kActiveDisplayNs;
    }
};

struct IngestResult {
    bool accepted = false;
    bool send_receipt = false;
    int channel = -1;
};

class ReceiverCore {
public:
    ReceiverCore() : cipher_(EVP_CIPHER_CTX_new()) {}

    ~ReceiverCore() {
        if (cipher_) EVP_CIPHER_CTX_free(cipher_);
    }

    ReceiverCore(const ReceiverCore&) = delete;
    ReceiverCore& operator=(const ReceiverCore&) = delete;

    bool init(const uint8_t key[16], unsigned target_ms, float initial_master_level = 0.25f) {
        if (!cipher_) return false;
        std::memcpy(key_, key, 16);
        set_target_ms(target_ms);
        set_master_level(initial_master_level);
        master_live_.store(false);
        return true;
    }

    void set_adaptive(bool enabled) { adaptive_.store(enabled); }
    bool adaptive() const { return adaptive_.load(); }

    // Only called with the playback writer joined and packet ingestion paused.
    void reset_output() {
        master_ramp_ = 0;
        output_peak_ = 0;
        limiter_ = {};
        for (auto& ch : channels_) {
            auto& q = ch.queue;
            q.read.store(q.write.load());
            q.playing = false;
            q.fraction = q.last = q.gain = q.average = 0;
            q.correction = 0;
            ch.reserve = ch.stable = 0;
            ch.has_held = false;
            ch.vocal.reset();
            ch.fader = 0;
        }
    }

    void set_target_ms(unsigned ms) {
        ms = std::clamp(ms, 2u, 80u);
        target_frames_.store(ms * 48u);
    }

    unsigned target_ms() const {
        return target_frames_.load() / 48u;
    }

    void set_master_live(bool live) {
        master_live_.store(live);
    }

    bool master_live() const {
        return master_live_.load();
    }

    void set_master_level(float level) {
        master_level_.store(std::clamp(level, 0.0f, 1.0f));
    }

    float master_level() const {
        return master_level_.load();
    }

    void set_channel_gain(size_t idx, float gain) {
        if (idx >= kMaxChannels) return;
        channels_[idx].gain.store(std::clamp(gain, 0.0f, 1.5f));
    }

    // Stays with the mixer strip when another singer takes the slot.
    void set_channel_effect(size_t idx, int effect, int amount) {
        if (idx >= kMaxChannels) return;
        channels_[idx].vocal.effect.store(std::clamp(effect, 0, kVoices - 1));
        channels_[idx].vocal.amount.store(std::clamp(amount, 0, 100));
    }

    void set_channel_muted(size_t idx, bool muted) {
        if (idx >= kMaxChannels) return;
        channels_[idx].muted.store(muted);
        update_queue_level(idx);
    }

    ChannelSlot& channel(size_t idx) { return channels_[idx]; }
    const ChannelSlot& channel(size_t idx) const { return channels_[idx]; }

    // Browser mics all arrive from the bridge's own address. The bridge names the
    // phone behind each of its ports before it relays that phone's first packet.
    void set_phone(uint32_t bridge_ip, uint16_t port, uint32_t phone_ip) {
        for (auto& r : relays_) {
            if (r.bridge_ip == bridge_ip && r.port == port) {
                r.phone_ip = phone_ip;
                return;
            }
        }
        relays_[relay_cursor_] = {bridge_ip, port, phone_ip};
        relay_cursor_ = (relay_cursor_ + 1) % relays_.size();
    }

    int take_output_peak() { return output_peak_.exchange(0); }

    uint64_t bad_packets() const { return bad_packets_; }

    void flush_timeouts(int64_t now_ns) {
        for (auto& ch : channels_) {
            ch.flush_if_expired(now_ns);
        }
    }

    IngestResult ingest_packet(const uint8_t* data, size_t len,
                               uint32_t source_ip_host, uint16_t source_port_host,
                               int64_t now_ns) {
        IngestResult out{};
        if (!cipher_ || len < kHeaderBytes + kTagBytes || (len % 2) != 0) {
            bad_packets_++;
            return out;
        }
        if (!is_private_ipv4(source_ip_host)) {
            bad_packets_++;
            return out;
        }
        const int frames = int((len - kHeaderBytes - kTagBytes) / 2);
        if (!is_valid_frame_count(frames)) {
            bad_packets_++;
            return out;
        }
        const uint64_t stream_id = read_be64(data);
        const uint32_t seq = read_be32(data + 8);
        const uint64_t frame_offset = read_be64(data + 12);
        if (seq >= 0x80000000u || frame_offset != uint64_t(seq) * uint64_t(frames) ||
            is_retired(stream_id)) {
            bad_packets_++;
            return out;
        }

        const size_t body_bytes = size_t(frames) * 2;
        uint8_t plain[kMaxPacketFrames * 2];
        int written = 0, final_len = 0;
        if (EVP_DecryptInit_ex(cipher_, EVP_aes_128_gcm(), nullptr, key_, data) != 1 ||
            EVP_DecryptUpdate(cipher_, nullptr, &written, data, int(kHeaderBytes)) != 1 ||
            EVP_DecryptUpdate(cipher_, plain, &written, data + kHeaderBytes, int(body_bytes)) != 1 ||
            EVP_CIPHER_CTX_ctrl(cipher_, EVP_CTRL_GCM_SET_TAG, int(kTagBytes),
                                const_cast<uint8_t*>(data + len - kTagBytes)) != 1 ||
            EVP_DecryptFinal_ex(cipher_, plain + written, &final_len) != 1 ||
            written + final_len != int(body_bytes)) {
            bad_packets_++;
            return out;
        }

        int slot = find_slot(stream_id);
        if (slot < 0) {
            const uint32_t phone = phone_for(source_ip_host, source_port_host);
            slot = allocate_slot(now_ns, phone);
            if (slot < 0) return out;
            if (channels_[slot].occupied) {
                retire(channels_[slot].stream_id);
            }
            channels_[slot].assign(stream_id, source_ip_host, source_port_host, frames, seq, phone);
            update_queue_level(size_t(slot));
        }

        auto& ch = channels_[slot];
        if (ch.frames != frames || ch.source_ip != source_ip_host || ch.source_port != source_port_host) {
            bad_packets_++;
            return out;
        }

        int16_t pcm[kMaxPacketFrames];
        for (int i = 0; i < frames; ++i) {
            const uint16_t lo = plain[2 * i];
            const uint16_t hi = plain[2 * i + 1];
            pcm[i] = int16_t(lo | (hi << 8));
        }

        out.channel = slot;
        out.accepted = ch.accept(seq, pcm, now_ns);
        out.send_receipt = out.accepted && (seq % 100 == 0);
        return out;
    }

    // Real-time audio thread entry point. Lock-free, no allocations.
    void render(float* stereo_interleaved, unsigned frames) {
        const unsigned target = target_frames_.load();
        const bool adapt = adaptive();
        const float goal = master_live_.load() ? master_level_.load() : 0.0f;

        float peak = 0;
        unsigned done = 0;
        while (done < frames) {
            const unsigned chunk = std::min<unsigned>(frames - done, 4096u);
            float mono[4096]{};
            for (auto& ch : channels_) {
                ch.add_voice(mono, chunk, target, adapt);
            }
            float* dst = stereo_interleaved + size_t(done) * 2;
            for (unsigned i = 0; i < chunk; ++i) {
                master_ramp_ += std::clamp(goal - master_ramp_, -0.004f, 0.004f);
                const float limited = limiter_.process(mono[i] * master_ramp_, kCeiling);
                peak = std::max(peak, std::abs(limited));
                dst[2 * i] = limited;
                dst[2 * i + 1] = limited;
            }
            done += chunk;
        }
        const int sample = int(peak * 32768.f);
        if (sample > output_peak_.load()) output_peak_.store(sample);
    }

private:
    void update_queue_level(size_t idx) {
        auto& ch = channels_[idx];
        ch.queue.level.store(ch.muted.load() ? 0.0f : 1.0f);
    }

    int find_slot(uint64_t stream_id) const {
        for (size_t i = 0; i < kMaxChannels; ++i) {
            if (channels_[i].occupied && channels_[i].stream_id == stream_id) {
                return int(i);
            }
        }
        return -1;
    }

    uint32_t phone_for(uint32_t ip, uint16_t port) const {
        for (const auto& r : relays_) {
            if (r.bridge_ip == ip && r.port == port) return r.phone_ip;
        }
        return ip;
    }

    int allocate_slot(int64_t now_ns, uint32_t phone) const {
        // A returning phone gets its previous number once its old stream is silent.
        // Two live senders at one address still get separate numbers.
        int previous = -1;
        for (size_t i = 0; i < kMaxChannels; ++i) {
            const auto& ch = channels_[i];
            if (ch.occupied && ch.phone_ip == phone && now_ns - ch.last_ns > kRejoinNs &&
                (previous < 0 || ch.last_ns < channels_[previous].last_ns)) {
                previous = int(i);
            }
        }
        if (previous >= 0) return previous;
        for (size_t i = 0; i < kMaxChannels; ++i) {
            if (!channels_[i].occupied) return int(i);
        }
        int best = -1;
        int64_t oldest = now_ns;
        for (size_t i = 0; i < kMaxChannels; ++i) {
            if (channels_[i].last_ns != 0 && (now_ns - channels_[i].last_ns) > kIdleReplaceNs) {
                if (best < 0 || channels_[i].last_ns < oldest) {
                    oldest = channels_[i].last_ns;
                    best = int(i);
                }
            }
        }
        return best;
    }

    bool is_retired(uint64_t stream_id) const {
        for (size_t i = 0; i < retired_count_; ++i) {
            if (retired_[i] == stream_id) return true;
        }
        return false;
    }

    void retire(uint64_t stream_id) {
        if (is_retired(stream_id)) return;
        if (retired_count_ < kMaxRetired) {
            retired_[retired_count_++] = stream_id;
        } else {
            retired_[retired_cursor_] = stream_id;
            retired_cursor_ = (retired_cursor_ + 1) % kMaxRetired;
        }
    }

    EVP_CIPHER_CTX* cipher_ = nullptr;
    uint8_t key_[16]{};
    std::array<ChannelSlot, kMaxChannels> channels_{};
    struct Relay { uint32_t bridge_ip = 0; uint16_t port = 0; uint32_t phone_ip = 0; };
    std::array<Relay, 16> relays_{};
    size_t relay_cursor_ = 0;
    std::array<uint64_t, kMaxRetired> retired_{};
    size_t retired_count_ = 0;
    size_t retired_cursor_ = 0;
    uint64_t bad_packets_ = 0;

    std::atomic<unsigned> target_frames_{12 * 48};
    std::atomic<bool> adaptive_{false};
    std::atomic<bool> master_live_{false};
    std::atomic<float> master_level_{0.25f};
    std::atomic<int> output_peak_{0};
    float master_ramp_ = 0.0f;
    Limiter limiter_;
};

} // namespace roommic
