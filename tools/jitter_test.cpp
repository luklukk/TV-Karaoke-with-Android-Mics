// Deterministic synthetic arrival and playback clocks. No real-time claims.
#include "../linux/panel.h"
#include <cassert>
#include <cstdio>
using namespace roommic;

static unsigned burst_train(bool adaptive) {
    ChannelSlot mic;
    int16_t packet[96]{};
    std::fill_n(packet,96,5000);
    mic.assign(1,1,1,96,0);
    unsigned pending=0;
    // Every 50 ms, hold four 2 ms packets and release with the fifth.
    for (unsigned tick=0; tick<12000; ++tick) {
        if (tick%3==0) {
            ++pending;
            if ((tick/3)%25 < 21) {
                while (pending) {
                    mic.queue.push(packet,96,1);
                    --pending;
                }
            }
        }
        if (tick%4==0) {
            float out[128]{};
            mic.mix(out,128,240,adaptive);
            assert(mic.effective >= 240 && mic.effective <= (adaptive ? 624 : 240));
            assert(mic.queue.depth() <= 1200);
            for (auto x : out) assert(std::isfinite(x) && std::abs(x)<1);
        }
    }
    const auto empty=mic.queue.starve.load();
    assert(!mic.queue.overflow.load());
    printf("%s mode: %u empty events, %u skips (frames), %u target frames\n",
           adaptive ? "adaptive":"fixed",empty,mic.queue.skipped.load(),mic.effective.load());
    return empty;
}

int main() {
    auto fixed=burst_train(false), adaptive=burst_train(true);
    assert(fixed>10 && adaptive<fixed/2);
    ReceiverCore core;
    uint8_t key[16]{};
    assert(core.init(key, 8));
    core.set_adaptive(true);
    auto& ch=core.channel(0);
    ch.assign(1,1,1,96,0);
    int16_t block[96]{};
    float mix[96]{};
    auto feed=[&](int packets) {
        while (packets-->0) ch.queue.push(block,96,1);
        ch.mix(mix,96,384,true);
    };
    for (int cycle=0;cycle<10;++cycle) {
        feed(8);
        for(int i=0;i<10;++i) feed(0);
    }
    assert(ch.effective==768);
    feed(8);
    for(int i=0;i<14000;++i) feed(1);
    assert(ch.effective==384);
    assert(ch.queue.depth() < 480);
    for(int i=0;i<12;++i) feed(0);
    assert(ch.effective>384);
    ch.assign(2,1,1,96,0);
    feed(0);
    assert(ch.effective==384);
    // An incomplete packet window from the previous singer cannot prime a new one.
    core.set_channel_gain(0, 1.5f);
    core.set_channel_muted(0, true);
    std::fill_n(block, 96, 24000);
    ch.queue.push(block, 96, 1);
    ch.assign(3, 2, 1, 480, 0);
    assert(!ch.muted && ch.gain == 0.75f);
    int16_t quiet[480]{};
    ch.queue.push(quiet, 480, 1);
    std::fill_n(mix, 96, 0.0f);
    ch.mix(mix, 96, 576, true);
    assert(ch.queue.depth() == 480 && !ch.queue.playing);
    for (float x : mix) assert(x == 0);
    const auto snapshot=panel_snapshot(core,{"streaming",96,2000,4000,1},0);
    assert(snapshot.find("\"empty\":0,\"full\":0,\"skipped\":0")!=std::string::npos);
    puts("Bounded reserve, stable release and session counters passed");
}
