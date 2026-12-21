// RoomMic multi-channel Linux receiver (PipeWire or direct ALSA).
// Uses the same encrypted UDP protocol and queue.h engine as Android RoomMic.
#include "core.h"
#include "panel.h"

#ifdef ROOMMIC_ALSA
#include "alsa.h"
#else
#include <pipewire/pipewire.h>
#include <spa/param/audio/format-utils.h>
#endif
#include <openssl/rand.h>

#include <arpa/inet.h>
#include <fcntl.h>
#include <ifaddrs.h>
#include <net/if.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include <atomic>
#include <cerrno>
#include <cmath>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

namespace {

volatile sig_atomic_t g_stop = 0;

void handle_signal(int) {
    g_stop = 1;
}

int64_t monotonic_ns() {
    timespec ts{};
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return int64_t(ts.tv_sec) * 1'000'000'000LL + int64_t(ts.tv_nsec);
}

std::string ip_to_string(uint32_t host_ip) {
    char buf[INET_ADDRSTRLEN]{};
    in_addr addr{};
    addr.s_addr = htonl(host_ip);
    inet_ntop(AF_INET, &addr, buf, sizeof(buf));
    return std::string(buf);
}

int interface_priority(const char* name) {
    if (!name) return 0;
    // Deprioritize virtual bridges/containers/VPNs so physical LAN wins by default.
    if (strncmp(name, "docker", 6) == 0 || strncmp(name, "br-", 3) == 0 ||
        strncmp(name, "virbr", 5) == 0 || strncmp(name, "veth", 4) == 0 ||
        strncmp(name, "podman", 6) == 0 || strncmp(name, "cni", 3) == 0 ||
        strncmp(name, "tailscale", 9) == 0 || strncmp(name, "wg", 2) == 0 ||
        strncmp(name, "tun", 3) == 0) {
        return 1;
    }
    // Prefer wired Ethernet over Wi-Fi.
    if (strncmp(name, "en", 2) == 0 || strncmp(name, "eth", 3) == 0) return 4;
    if (strncmp(name, "wl", 2) == 0) return 3;
    return 2;
}

std::string detect_lan_ip(std::string* out_iface = nullptr) {
    ifaddrs* list = nullptr;
    if (getifaddrs(&list) != 0) return {};
    int best_prio = -1;
    std::string best_ip;
    std::string best_if;
    for (ifaddrs* it = list; it != nullptr; it = it->ifa_next) {
        if (!it->ifa_addr || it->ifa_addr->sa_family != AF_INET) continue;
        if ((it->ifa_flags & IFF_UP) == 0 || (it->ifa_flags & IFF_LOOPBACK) != 0) continue;
        auto* sin = reinterpret_cast<sockaddr_in*>(it->ifa_addr);
        uint32_t host_ip = ntohl(sin->sin_addr.s_addr);
        if (!roommic::is_private_ipv4(host_ip)) continue;
        int prio = interface_priority(it->ifa_name);
        if (prio > best_prio) {
            best_prio = prio;
            best_ip = ip_to_string(host_ip);
            best_if = it->ifa_name ? it->ifa_name : "";
        }
    }
    freeifaddrs(list);
    if (out_iface) *out_iface = best_if;
    return best_ip;
}

#ifdef ROOMMIC_ALSA
using AudioEngine = roommic::AlsaOutput;
constexpr const char* backend = "ALSA";
#else
constexpr const char* backend = "PipeWire";
struct AudioEngine {
    const char* status() const {
        return pw_stream_state_as_string(static_cast<pw_stream_state>(state.load()));
    }
    unsigned buffer_frames = 0;
    std::atomic<uint64_t> xruns{0};
    roommic::ReceiverCore* core = nullptr;
    pw_thread_loop* loop = nullptr;
    pw_stream* stream = nullptr;
    pw_stream_events events{};

    std::atomic<int> state{PW_STREAM_STATE_UNCONNECTED};
    std::atomic<uint32_t> burst_frames{0};
    std::atomic<int64_t> callback_gap_us{0};
    std::atomic<int64_t> delay_us{-1};
    std::atomic<uint64_t> callbacks{0};
    int64_t last_cb_ns = 0;

    static void on_state_changed(void* userdata, pw_stream_state /*old_state*/,
                                 pw_stream_state new_state, const char* error) {
        auto* self = static_cast<AudioEngine*>(userdata);
        self->state.store(int(new_state));
        if (new_state == PW_STREAM_STATE_ERROR && error) {
            fprintf(stderr, "PipeWire stream error: %s\n", error);
        }
    }

    static void on_process(void* userdata) {
        auto* self = static_cast<AudioEngine*>(userdata);
        pw_buffer* b = pw_stream_dequeue_buffer(self->stream);
        if (!b) return;

        spa_buffer* buf = b->buffer;
        float* dst = static_cast<float*>(buf->datas[0].data);
        if (!dst) {
            pw_stream_queue_buffer(self->stream, b);
            return;
        }

        constexpr uint32_t kStride = 2 * sizeof(float);
        const uint32_t max_frames = buf->datas[0].maxsize / kStride;
        uint32_t n = max_frames;
        if (b->requested > 0 && b->requested < max_frames) {
            n = uint32_t(b->requested);
        }

        const int64_t now = monotonic_ns();
        if (self->last_cb_ns != 0) {
            self->callback_gap_us.store((now - self->last_cb_ns) / 1000);
        }
        self->last_cb_ns = now;
        self->burst_frames.store(n);
        self->callbacks.fetch_add(1, std::memory_order_relaxed);

        pw_time t{};
        if (pw_stream_get_time_n(self->stream, &t, sizeof(t)) == 0 && t.rate.denom > 0) {
            const int64_t delay_us =
                (int64_t(t.delay) * 1'000'000LL * int64_t(t.rate.num)) / int64_t(t.rate.denom);
            self->delay_us.store(delay_us);
        }

        self->core->render(dst, n);

        buf->datas[0].chunk->offset = 0;
        buf->datas[0].chunk->stride = kStride;
        buf->datas[0].chunk->size = n * kStride;
        pw_stream_queue_buffer(self->stream, b);
    }

    bool start(roommic::ReceiverCore* receiver_core, uint32_t quantum, const std::string& sink_name) {
        core = receiver_core;
        loop = pw_thread_loop_new("roommic-pw", nullptr);
        if (!loop) {
            fprintf(stderr, "Failed to create PipeWire thread loop.\n");
            return false;
        }

        pw_thread_loop_lock(loop);

        char latency_prop[32];
        snprintf(latency_prop, sizeof(latency_prop), "%u/48000", quantum);
        pw_properties* props = pw_properties_new(
            PW_KEY_MEDIA_TYPE, "Audio",
            PW_KEY_MEDIA_CATEGORY, "Playback",
            PW_KEY_MEDIA_ROLE, "Music",
            PW_KEY_APP_NAME, "RoomMic",
            PW_KEY_NODE_NAME, "roommic-receiver",
            PW_KEY_NODE_DESCRIPTION, "RoomMic Karaoke Receiver",
            PW_KEY_NODE_LATENCY, latency_prop,
            nullptr);
        if (!sink_name.empty()) {
            pw_properties_set(props, PW_KEY_TARGET_OBJECT, sink_name.c_str());
        }

        events = {};
        events.version = PW_VERSION_STREAM_EVENTS;
        events.state_changed = &AudioEngine::on_state_changed;
        events.process = &AudioEngine::on_process;

        stream = pw_stream_new_simple(
            pw_thread_loop_get_loop(loop),
            "RoomMic Receiver",
            props,
            &events,
            this);
        if (!stream) {
            pw_thread_loop_unlock(loop);
            fprintf(stderr, "Failed to create PipeWire stream.\n");
            return false;
        }

        uint8_t pod_buf[1024];
        spa_pod_builder builder{};
        builder.data = pod_buf;
        builder.size = sizeof(pod_buf);

        spa_audio_info_raw info{};
        info.format = SPA_AUDIO_FORMAT_F32;
        info.rate = 48000;
        info.channels = 2;
        info.position[0] = SPA_AUDIO_CHANNEL_FL;
        info.position[1] = SPA_AUDIO_CHANNEL_FR;

        const spa_pod* params[1];
        params[0] = spa_format_audio_raw_build(&builder, SPA_PARAM_EnumFormat, &info);

        const int rc = pw_stream_connect(
            stream,
            PW_DIRECTION_OUTPUT,
            PW_ID_ANY,
            static_cast<pw_stream_flags>(
                PW_STREAM_FLAG_AUTOCONNECT |
                PW_STREAM_FLAG_MAP_BUFFERS |
                PW_STREAM_FLAG_RT_PROCESS),
            params,
            1);

        pw_thread_loop_unlock(loop);

        if (rc < 0) {
            fprintf(stderr, "Failed to connect PipeWire stream (err=%d: %s).\n", rc, strerror(-rc));
            if (rc == -EHOSTDOWN) {
                fprintf(stderr, "Hint: ensure PipeWire is running for uid %u and XDG_RUNTIME_DIR contains pipewire-0.\n",
                        unsigned(geteuid()));
            }
            return false;
        }
        if (pw_thread_loop_start(loop) < 0) {
            fprintf(stderr, "Failed to start PipeWire thread loop.\n");
            return false;
        }
        return true;
    }

    void stop() {
        if (!loop) return;
        pw_thread_loop_lock(loop);
        if (stream) {
            pw_stream_destroy(stream);
            stream = nullptr;
        }
        pw_thread_loop_unlock(loop);
        pw_thread_loop_stop(loop);
        pw_thread_loop_destroy(loop);
        loop = nullptr;
    }
};

#endif

pid_t start_mdns_advertisement() {
    const char* candidates[] = {"/usr/bin/avahi-publish-service", "/usr/local/bin/avahi-publish-service"};
    const char* exe = nullptr;
    for (const char* path : candidates) {
        if (access(path, X_OK) == 0) {
            exe = path;
            break;
        }
    }
    if (!exe) return -1;

    pid_t pid = fork();
    if (pid == 0) {
        prctl(PR_SET_PDEATHSIG, SIGTERM);
        int devnull = open("/dev/null", O_WRONLY);
        if (devnull >= 0) {
            dup2(devnull, STDOUT_FILENO);
            dup2(devnull, STDERR_FILENO);
            close(devnull);
        }
        execl(exe, "avahi-publish-service", "RoomMic", "_roommic._udp", "41748", nullptr);
        _exit(127);
    }
    return pid;
}

void stop_mdns_advertisement(pid_t pid) {
    if (pid <= 0) return;
    kill(pid, SIGTERM);
    waitpid(pid, nullptr, 0);
}

void print_key(const std::string& ip, const std::string& iface, const std::string& room_code) {
    printf("LAN IP   : %s%s%s (UDP %u)\n",
           ip.c_str(),
           iface.empty() ? "" : " on ",
           iface.c_str(),
           unsigned(roommic::kPort));
    printf("Room code: %s\n", room_code.c_str());
}

void print_help() {
    puts("Commands (press Return after each):");
    puts("  u            Unmute master output");
    puts("  m            Mute master output");
    puts("  v <0-100>    Set master volume %");
    puts("  c <1-4> <0-150>  Set singer channel gain %");
    puts("  c <1-4> m|u  Mute or unmute singer channel");
    puts("  t <2-80>     Set receive queue target (ms)");
    puts("  s            Print status snapshot");
    puts("  k            Reprint LAN IP and room key");
    puts("  q            Quit cleanly");
}

void print_usage(const char* argv0) {
    printf("Usage: %s [options]\n"
           "  --bind <IP>       Private LAN IPv4 to bind (default: auto-detect, prefers Ethernet)\n"
           "  --target <ms>     Receive queue target in ms, 2..80 (default: 12)\n"
           "  --quantum <fr>    Requested period/quantum at 48 kHz: 64, 96, 128, 256, 512 (default: 128)\n"
           "  --sink <name>     Output name (ALSA default hw:PCH,0 or default PipeWire sink)\n"
           "  --master <pct>    Initial unmuted master level %%, 1..100 (default: 25; starts muted)\n"
           "  --key <code>      Use explicit room code (4-20 chars, e.g. K7P-4M9) or 32-hex key (default: random 6-char code)\n"
           "  --seconds <sec>   Auto-stop after N seconds (default: 0 = run until quit)\n"
           "  --no-mdns         Disable Avahi _roommic._udp service advertisement\n"
           "  --quiet           Suppress 1 Hz periodic status lines (use 's' for snapshots)\n"
           "  -h, --help        Show this help\n",
           argv0);
}

void print_status(double elapsed_s, roommic::ReceiverCore& core, AudioEngine& audio, int64_t now_ns) {
    const char* st_name = audio.status();
    const int64_t delay_us = audio.delay_us.load();
    printf("[%.1fs] output=%s burst=%u gap=%lldus delay=%.2fms target=%ums master=%s(%d%%) bad=%llu",
           elapsed_s,
           st_name,
           unsigned(audio.burst_frames),
           static_cast<long long>(audio.callback_gap_us.load()),
           delay_us >= 0 ? (double(delay_us) / 1000.0) : -1.0,
           core.target_ms(),
           core.master_live() ? "LIVE" : "MUTED",
           int(std::lround(core.master_level() * 100.0f)),
           static_cast<unsigned long long>(core.bad_packets()));

    bool any_active = false;
    for (size_t i = 0; i < roommic::kMaxChannels; ++i) {
        auto& ch = core.channel(i);
        if (!ch.is_recent(now_ns)) continue;
        any_active = true;
        const int peak = ch.queue.peak.exchange(0);
        const double dbfs = peak > 0 ? 20.0 * std::log10(double(peak) / 32768.0) : -99.0;
        printf("\n   #%zu %s:%u  %.1fms PCM  q=%.2fms  jit=%.2fms  gaps=%.2f%%  late=%llu  empty=%u  skip=%u  trim=%dppm  lvl=%d%%%s  peak=%.1fdBFS",
               i + 1,
               ip_to_string(ch.source_ip).c_str(),
               unsigned(ch.source_port),
               double(ch.frames) / 48.0,
               double(ch.queue.depth()) / 48.0,
               ch.jitter_ms,
               ch.gap_percent(),
               static_cast<unsigned long long>(ch.late),
               ch.queue.starve.load(),
               ch.queue.skipped.load(),
               ch.queue.correction.load(),
               int(std::lround(ch.gain.load() * 100.0f)),
               ch.muted.load() ? "(M)" : "",
               dbfs);
    }
    if (!any_active) {
        printf(" | waiting for phone sender");
    }
    putchar('\n');
    fflush(stdout);
}

} // namespace

#ifdef ROOMMIC_EMBEDDED
extern "C" int roommic_receiver(int argc, char** argv) {
#else
int main(int argc, char** argv) {
#endif
    std::string bind_ip;
    std::string sink_name;
    std::string explicit_key;
    unsigned target_ms = 12;
    uint32_t quantum = 128;
    int master_pct = 25;
    int seconds = 0;
    bool use_mdns = true;
    bool quiet = false;
    bool panel = false;

    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        auto need_val = [&](const char* flag) -> const char* {
            if (i + 1 >= argc) {
                fprintf(stderr, "Missing value for %s\n", flag);
                exit(1);
            }
            return argv[++i];
        };
        if (arg == "-h" || arg == "--help") {
            print_usage(argv[0]);
            return 0;
        } else if (arg == "--bind") {
            bind_ip = need_val("--bind");
        } else if (arg == "--target") {
            target_ms = unsigned(atoi(need_val("--target")));
        } else if (arg == "--quantum") {
            quantum = uint32_t(atoi(need_val("--quantum")));
        } else if (arg == "--sink") {
            sink_name = need_val("--sink");
        } else if (arg == "--master") {
            master_pct = atoi(need_val("--master"));
        } else if (arg == "--key") {
            explicit_key = need_val("--key");
        } else if (arg == "--seconds") {
            seconds = atoi(need_val("--seconds"));
        } else if (arg == "--no-mdns") {
            use_mdns = false;
        } else if (arg == "--panel") {
            panel = true;
            quiet = true;
        } else if (arg == "--quiet") {
            quiet = true;
        } else {
            fprintf(stderr, "Unknown option: %s\n", arg.c_str());
            print_usage(argv[0]);
            return 1;
        }
    }

    if (target_ms < 2 || target_ms > 80) {
        fprintf(stderr, "--target must be between 2 and 80 ms\n");
        return 1;
    }
    if (quantum != 64 && quantum != 96 && quantum != 128 && quantum != 256 && quantum != 512) {
        fprintf(stderr, "--quantum must be 64, 96, 128, 256, or 512\n");
        return 1;
    }
    if (master_pct < 1 || master_pct > 100) {
        fprintf(stderr, "--master must be between 1 and 100\n");
        return 1;
    }
    if (seconds < 0 || seconds > 86400) {
        fprintf(stderr, "--seconds must be between 0 and 86400\n");
        return 1;
    }

    std::string detected_iface;
    std::string display_ip = bind_ip;
    bool bind_any = (bind_ip == "0.0.0.0");
    if (bind_ip.empty()) {
        bind_ip = detect_lan_ip(&detected_iface);
        display_ip = bind_ip;
        if (bind_ip.empty()) {
            fprintf(stderr, "Could not auto-detect a private IPv4 address. Pass --bind <LAN_IP>.\n");
            return 1;
        }
    } else if (bind_any) {
        display_ip = detect_lan_ip(&detected_iface);
        if (display_ip.empty()) display_ip = "0.0.0.0";
    }

    sockaddr_in local{};
    local.sin_family = AF_INET;
    local.sin_port = htons(roommic::kPort);
    if (bind_any) {
        local.sin_addr.s_addr = INADDR_ANY;
    } else {
        if (inet_pton(AF_INET, bind_ip.c_str(), &local.sin_addr) != 1 ||
            !roommic::is_private_ipv4(ntohl(local.sin_addr.s_addr))) {
            fprintf(stderr, "--bind must be a private IPv4 address (10.x, 172.16-31.x, 192.168.x) or 0.0.0.0\n");
            return 1;
        }
    }

    uint8_t key[16]{};
    std::string room_code = explicit_key;
    if (room_code.empty()) {
        if (!roommic::generate_room_code(room_code)) {
            fprintf(stderr, "Failed to generate random room code\n");
            return 1;
        }
    }
    if (!roommic::derive_room_key(room_code.c_str(), key)) {
        fprintf(stderr, "--key must be a 4-20 char room code (e.g. K7P-4M9) or 32 hex characters\n");
        return 1;
    }

    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0) {
        perror("socket");
        return 1;
    }
    // A second receiver on the same address would silently steal the first one's packets.
    // Hint voice DSCP EF on outgoing receipts when LAN honors it.
    int tos = 46 << 2;
    setsockopt(fd, IPPROTO_IP, IP_TOS, &tos, sizeof(tos));
    if (bind(fd, reinterpret_cast<sockaddr*>(&local), sizeof(local)) < 0) {
        perror("bind");
        close(fd);
        return 1;
    }

    roommic::ReceiverCore core;
    if (!core.init(key, target_ms, float(master_pct) / 100.0f)) {
        fprintf(stderr, "Failed to initialize OpenSSL receiver core\n");
        close(fd);
        return 1;
    }

    signal(SIGINT, handle_signal);
    signal(SIGTERM, handle_signal);
    signal(SIGHUP, handle_signal);

#ifndef ROOMMIC_ALSA
    // Allow running via `sudo -iu <desktop-user>` over SSH when XDG_RUNTIME_DIR wasn't preserved.
    const char* xdg = getenv("XDG_RUNTIME_DIR");
    if (!xdg || !*xdg) {
        char runtime_dir[64];
        snprintf(runtime_dir, sizeof(runtime_dir), "/run/user/%u", unsigned(geteuid()));
        char pw_sock[96];
        snprintf(pw_sock, sizeof(pw_sock), "%s/pipewire-0", runtime_dir);
        if (access(pw_sock, F_OK) == 0) {
            setenv("XDG_RUNTIME_DIR", runtime_dir, 1);
        }
    }

    pw_init(&argc, &argv);
#endif
#if defined(ROOMMIC_ALSA) || defined(ROOMMIC_SHARED)
    core.set_adaptive(true);
#endif
    AudioEngine audio;
    if (!audio.start(&core, quantum, sink_name)) {
#ifndef ROOMMIC_ALSA
        pw_deinit();
#endif
        close(fd);
        return 1;
    }

    pid_t mdns_pid = -1;
    if (use_mdns) {
        mdns_pid = start_mdns_advertisement();
    }

    const bool interactive = !panel && isatty(STDIN_FILENO) && isatty(STDOUT_FILENO);
    std::string control;
    if (panel) {
        // Only validated IPs and freshly generated codes enter the startup message.
        if (!explicit_key.empty() || isatty(STDOUT_FILENO)) {
            fprintf(stderr, "The panel requires a private pipe and a generated code.\n");
            g_stop = 1;
        } else {
            signal(SIGPIPE, SIG_IGN);
            printf("{\"ip\":\"%s\",\"code\":\"%s\",\"quantum\":%u}\n",
                   display_ip.c_str(), room_code.c_str(), quantum);
            fflush(stdout);
            if (fcntl(STDOUT_FILENO, F_SETFL, fcntl(STDOUT_FILENO, F_GETFL) | O_NONBLOCK) < 0)
                g_stop = 1;
        }
    } else {
        printf("RoomMic Linux %s receiver · 48 kHz · %zu channels · quantum %u (%.2f ms) · target %u ms · MUTED\n",
               backend, roommic::kMaxChannels, quantum, double(quantum) / 48.0, target_ms);
        if (!sink_name.empty()) {
            printf("Sink    : %s\n", sink_name.c_str());
        }
        print_key(display_ip, detected_iface, room_code);
        if (use_mdns) {
            if (mdns_pid > 0) {
                puts("mDNS    : advertising _roommic._udp (Find receiver in phone app)");
            } else {
                puts("mDNS    : avahi-publish-service not found (optional: sudo apt install avahi-utils)");
            }
        }
        if (interactive) {
            print_help();
        }
        fflush(stdout);
    }

    const int64_t start_ns = monotonic_ns();
    int64_t last_control_ns = start_ns;
    int64_t next_report_ns = start_ns + (panel ? 0 : 1'000'000'000LL);
    uint8_t packet[1024];

    int result = 0;
    while (!g_stop) {
#ifdef ROOMMIC_ALSA
        if (int failure = audio.failure.load()) {
            fprintf(stderr, "ALSA playback failed: %s\n", snd_strerror(failure));
            result = 1;
            break;
        }
#elif defined(ROOMMIC_SHARED)
        if (audio.state.load() == PW_STREAM_STATE_ERROR) {
            result = 1;
            break;
        }
#endif
        const int64_t now = monotonic_ns();
        core.flush_timeouts(now);

        const double elapsed_s = double(now - start_ns) / 1e9;
        if (seconds > 0 && elapsed_s >= double(seconds)) break;

        // Fail closed if the desktop event loop freezes with a live microphone.
        if (panel && now-last_control_ns > 4'000'000'000LL) break;
        if (panel && now >= next_report_ns) {
            // One atomic pipe write. Skip stale frames if the desktop is busy.
            const auto snapshot = roommic::panel_snapshot(core, {
                audio.status(), audio.burst_frames,
                audio.callback_gap_us.load(), audio.delay_us.load(), audio.callbacks.load(),
                backend, audio.buffer_frames, audio.xruns.load(),
#ifdef ROOMMIC_ALSA
                audio.requested, audio.periods, audio.revision, audio.restored
#endif
            }, now);
            if (snapshot.size() > 4096) break;
            const auto n = write(STDOUT_FILENO, snapshot.data(), snapshot.size());
            if (n < 0 && errno != EAGAIN && errno != EINTR) break;
            next_report_ns = now + 66'666'667LL;
        }
        if (!quiet && now >= next_report_ns) {
            print_status(elapsed_s, core, audio, now);
            next_report_ns = now + 1'000'000'000LL;
        }

        pollfd fds[2]{
            {fd, POLLIN, 0},
            {(interactive || panel) ? STDIN_FILENO : -1, POLLIN, 0},
        };
        const int ready = poll(fds, 2, 5);
        if (ready < 1) continue;

        if (panel && (fds[1].revents & (POLLHUP | POLLERR | POLLNVAL))) break;
        if (panel && (fds[1].revents & POLLIN)) {
            char chunk[512];
            const auto n = read(STDIN_FILENO, chunk, sizeof chunk);
            if (n <= 0) break;
            last_control_ns = now;
            control.append(chunk, size_t(n));
            size_t eol;
            while ((eol=control.find('\n')) != std::string::npos) {
                const auto line = control.substr(0,eol);
#ifdef ROOMMIC_ALSA
                unsigned period, count;
                char extra;
                if (sscanf(line.c_str(), "a %u %u %c", &period, &count, &extra) == 2)
                    audio.resize(core, period, count);
                else
#endif
#if defined(ROOMMIC_ALSA) || defined(ROOMMIC_SHARED)
                if (line == "j 0" || line == "j 1")
                    core.set_adaptive(line == "j 1");
                else
#endif
                if (!roommic::panel_command(core, line.c_str())) {
                    g_stop = 1;
                    break;
                }
                control.erase(0,eol+1);
            }
            if (control.size()>128 || g_stop) break;
            next_report_ns = now;
        } else if (fds[1].revents & POLLIN) {
            char line[128]{};
            if (!fgets(line, sizeof(line), stdin)) break;
            char cmd = 0;
            if (sscanf(line, " %c", &cmd) == 1) {
                if (cmd == 'q' || cmd == 'Q') {
                    break;
                } else if (cmd == 'u' || cmd == 'U') {
                    core.set_master_live(true);
                    printf("Master LIVE (%d%%)\n", int(std::lround(core.master_level() * 100.0f)));
                } else if (cmd == 'm' || cmd == 'M') {
                    core.set_master_live(false);
                    puts("Master MUTED");
                } else if (cmd == 'v' || cmd == 'V') {
                    int pct = -1;
                    if (sscanf(line, " %*c %d", &pct) == 1 && pct >= 0 && pct <= 100) {
                        core.set_master_level(float(pct) / 100.0f);
                        printf("Master volume %d%% (%s)\n", pct, core.master_live() ? "LIVE" : "MUTED");
                    } else {
                        puts("Usage: v <0-100>");
                    }
                } else if (cmd == 't' || cmd == 'T') {
                    int ms = -1;
                    if (sscanf(line, " %*c %d", &ms) == 1 && ms >= 2 && ms <= 80) {
                        core.set_target_ms(unsigned(ms));
                        printf("Queue target %u ms\n", core.target_ms());
                    } else {
                        puts("Usage: t <2-80>");
                    }
                } else if (cmd == 'c' || cmd == 'C') {
                    int ch_num = 0;
                    char arg[32]{};
                    if (sscanf(line, " %*c %d %31s", &ch_num, arg) == 2 &&
                        ch_num >= 1 && ch_num <= int(roommic::kMaxChannels)) {
                        const size_t idx = size_t(ch_num - 1);
                        if (arg[0] == 'm' || arg[0] == 'M') {
                            core.set_channel_muted(idx, true);
                            printf("Channel #%d MUTED\n", ch_num);
                        } else if (arg[0] == 'u' || arg[0] == 'U') {
                            core.set_channel_muted(idx, false);
                            printf("Channel #%d unmuted (%d%%)\n", ch_num,
                                   int(std::lround(core.channel(idx).gain.load() * 100.0f)));
                        } else {
                            char* endp = nullptr;
                            long pct = strtol(arg, &endp, 10);
                            if (endp != arg && *endp == '\0' && pct >= 0 && pct <= 150) {
                                core.set_channel_gain(idx, float(pct) / 100.0f);
                                printf("Channel #%d gain %ld%%\n", ch_num, pct);
                            } else {
                                puts("Usage: c <1-4> <0-150|m|u>");
                            }
                        }
                    } else {
                        puts("Usage: c <1-4> <0-150|m|u>");
                    }
                } else if (cmd == 's' || cmd == 'S') {
                    print_status(double(monotonic_ns() - start_ns) / 1e9, core, audio, monotonic_ns());
                } else if (cmd == 'k' || cmd == 'K') {
                    print_key(display_ip, detected_iface, room_code);
                } else if (cmd == 'h' || cmd == 'H' || cmd == '?') {
                    print_help();
                } else {
                    puts("Unknown command. Enter 'h' for help.");
                }
                fflush(stdout);
            }
        }

        if (fds[0].revents & POLLIN) {
            sockaddr_in from{};
            socklen_t from_len = sizeof(from);
            const ssize_t len = recvfrom(fd, packet, sizeof(packet), 0,
                                         reinterpret_cast<sockaddr*>(&from), &from_len);
            if (len <= 0) continue;
            const int64_t arrival_ns = monotonic_ns();
            const uint32_t src_ip = ntohl(from.sin_addr.s_addr);
            const uint16_t src_port = ntohs(from.sin_port);
            const auto res = core.ingest_packet(packet, size_t(len), src_ip, src_port, arrival_ns);
            if (res.send_receipt) {
                sendto(fd, packet + len - roommic::kTagBytes, roommic::kTagBytes, 0,
                       reinterpret_cast<sockaddr*>(&from), from_len);
            }
        }
    }

    core.set_master_live(false);
    stop_mdns_advertisement(mdns_pid);
    audio.stop();
#ifndef ROOMMIC_ALSA
    pw_deinit();
#endif
    close(fd);
    if (!panel) puts("RoomMic Linux receiver stopped.");
    return result;
}
