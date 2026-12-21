// Exercise real libasound PCM conversion with its file plugin and a null slave.
#include "../linux/alsa.h"
#include <cassert>
#include <fstream>
#include <unistd.h>

int main() {
    uint8_t key[16]{};
    roommic::ReceiverCore core;
    assert(core.init(key, 12));
    roommic::AlsaOutput output;
    assert(!output.start(&core, 128, "hw:NONEXISTENT,0"));
    for (bool live : {false, true}) {
        core.set_master_live(live);
        int16_t data[576];
        std::fill_n(data, 576, 8000);
        core.channel(0).queue.push(data, 576, 1);
        roommic::AlsaOutput test;
        assert(test.start(&core, 128, "file:/tmp/roommic-test.raw"));
        for (int i=0; i<1000 && test.callbacks.load()<8; ++i) usleep(100);
        test.stop();
        assert(test.callbacks.load() >= 8 && !test.failure.load());
        assert(test.burst_frames == 128 && test.buffer_frames == 384);
        int16_t out[2048];
        std::ifstream file("/tmp/roommic-test.raw", std::ios::binary);
        assert(file.read(reinterpret_cast<char*>(out), sizeof(out)));
        int peak = 0;
        for (int i=0; i<2048; i+=2) {
            assert(out[i] == out[i+1]);
            peak = std::max(peak, std::abs(int(out[i])));
        }
        assert(live ? (peak > 500 && peak <= 2000) : peak == 0);
        unlink("/tmp/roommic-test.raw");
    }
    puts("ALSA writer, stereo PCM, gain, mute and missing device tests passed");
}
