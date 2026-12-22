#pragma once

#include "core.h"
#include <arpa/inet.h>
#include <cstdio>
#include <sstream>

namespace roommic {

// Called only by the packet loop. No GUI objects or locks on the PipeWire thread.
struct OutputStats {
    const char* state;
    unsigned burst;
    int64_t gap_us;
    int64_t delay_us;
    uint64_t callbacks;
};

inline std::string panel_snapshot(ReceiverCore& core, const OutputStats& audio, int64_t now) {
    std::ostringstream out;
    out << "{\"state\":\"" << audio.state << "\",\"burst\":" << audio.burst
        << ",\"gap_us\":" << audio.gap_us << ",\"delay_us\":" << audio.delay_us
        << ",\"adaptive\":" << core.adaptive()
        << ",\"callbacks\":" << audio.callbacks << ",\"bad\":" << core.bad_packets()
        << ",\"target\":" << core.target_ms() << ",\"live\":" << core.master_live()
        << ",\"master\":" << std::lround(core.master_level()*100)
        << ",\"output\":" << core.take_output_peak() << ",\"channels\":[";
    for (size_t i = 0; i < kMaxChannels; ++i) {
        auto& ch = core.channel(i);
        const uint32_t ip = ch.phone_ip;
        if (i) out << ',';
        out << "{\"active\":" << ch.is_recent(now) << ",\"ip\":\""
            << (ip>>24) << '.' << ((ip>>16)&255) << '.' << ((ip>>8)&255) << '.' << (ip&255)
            << "\",\"peak\":" << ch.queue.peak.exchange(0)
            << ",\"gain\":" << std::lround(ch.gain.load()*100) << ",\"muted\":" << ch.muted.load()
            << ",\"effect\":" << ch.vocal.effect.load() << ",\"amount\":" << ch.vocal.amount.load()
            << ",\"depth\":" << ch.queue.depth() << ",\"frames\":" << ch.frames
            << ",\"jitter\":" << ch.jitter_ms << ",\"loss\":" << ch.gap_percent()
            << ",\"late\":" << ch.late << ",\"empty\":" << (ch.queue.starve.load() - ch.initial_empty)
            << ",\"full\":" << (ch.queue.overflow.load() - ch.initial_full) << ",\"skipped\":" << (ch.queue.skipped.load() - ch.initial_skipped)
            << ",\"effective\":" << ch.effective.load()
            << ",\"trim\":" << ch.queue.correction.load() << '}';
    }
    out << "]}\n";
    return out.str();
}

// Subset of the same commands as the interactive terminal, without terminal output.
inline bool panel_command(ReceiverCore& core, const char* line) {
    if (!std::strcmp(line,"q")) { core.set_master_live(false); return false; }
    if (!std::strcmp(line,"m")) core.set_master_live(false);
    else if (!std::strcmp(line,"u")) core.set_master_live(true);
    else if (!std::strcmp(line,"j 0") || !std::strcmp(line,"j 1")) core.set_adaptive(line[2]=='1');
    else {
        int value=0, idx=0, amount=0;
        char arg=0, extra=0;
        char bridge[16]{}, phone[16]{};
        in_addr from{}, to{};
        if (std::sscanf(line,"v %d %c",&value,&extra)==1 && value>=0 && value<=100)
            core.set_master_level(value/100.f);
        else if (std::sscanf(line,"t %d %c",&value,&extra)==1 && value>=2 && value<=80)
            core.set_target_ms(unsigned(value));
        else if (std::sscanf(line,"c %d %d %c",&idx,&value,&extra)==2 &&
                 idx>=1 && idx<=int(kMaxChannels) && value>=0 && value<=150)
            core.set_channel_gain(idx-1,value/100.f);
        else if (std::sscanf(line,"c %d %c %c",&idx,&arg,&extra)==2 &&
                 idx>=1 && idx<=int(kMaxChannels) && (arg=='u'||arg=='m'))
            core.set_channel_muted(idx-1,arg=='m');
        else if (std::sscanf(line,"e %d %d %d %c",&idx,&value,&amount,&extra)==3 &&
                 idx>=1 && idx<=int(kMaxChannels) && value>=0 && value<kEffects && amount>=0 && amount<=100)
            core.set_channel_effect(idx-1,value,amount);
        // Sent by the LAN server only. Mixer clients cannot pass this command.
        else if (std::sscanf(line,"p %15s %d %15s %c",bridge,&value,phone,&extra)==3 &&
                 value>0 && value<65536 && inet_pton(AF_INET,bridge,&from)==1 &&
                 inet_pton(AF_INET,phone,&to)==1)
            core.set_phone(ntohl(from.s_addr),uint16_t(value),ntohl(to.s_addr));
    }
    return true;
}
} // namespace roommic
