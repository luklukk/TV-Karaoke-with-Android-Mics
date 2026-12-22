// Simulated devices for Qt integration tests. No networking or PipeWire.
#include "../linux/panel.h"
#include <iostream>
#include <poll.h>
#include <unistd.h>
#include <cassert>

int main(int argc, char** argv) {
    using namespace roommic;
    setvbuf(stdin,nullptr,_IONBF,0);
    ReceiverCore core;
    uint8_t key[16]{};
    assert(core.init(key,12));
    assert(!core.master_live());
    panel_command(core,"u");
    assert(core.master_live());
    panel_command(core,"m");
    assert(!core.master_live());
    panel_command(core,"c 1 145");
    panel_command(core,"c 1 151");
    assert(core.channel(0).gain.load()==1.45f);
    panel_command(core,"c 1 75");
    panel_command(core,"t 81");
    assert(core.target_ms()==12);
    panel_command(core,"p 192.168.1.2 41000 192.168.1.77");
    for(int i=1;i<argc;i++)if(!std::strcmp(argv[i],"--bind")) {
        std::cerr<<"bind: Address already in use\n";
        return 1;
    }
    std::cout << "{\"code\":\"K7P-4M9\",\"ip\":\"192.168.1.28\",\"quantum\":128}\n";
    uint64_t iteration=0;
    while(true) {
        for(int i=0;i<3;++i) {
            auto& c=core.channel(i);
            c.assign(i+1,0xc0a80140+i,41678,240,0);
            c.last_ns=1;
            c.received=300;
            c.jitter_ms=1.22+i*.31;
            int16_t pcm[240];
            for(int k=0;k<240;++k) pcm[k]=int16_t((k/24)%2 ? 9200-i*3800 : i*3800-9200);
            if (!iteration) c.queue.push(pcm,240,1);
            c.queue.push(pcm,128,1);
        }
        float dst[480];
        core.render(dst,128);
        const auto line=panel_snapshot(core,{"streaming",128,2650,4400,++iteration},5);
        assert(line.size()<4096);
        std::cout << line << std::flush;
        pollfd in{STDIN_FILENO,POLLIN,0};
        if(poll(&in,1,66)>0) {
            char command[128];
            if(!fgets(command,sizeof command,stdin))break;
            command[strcspn(command,"\n")]=0;
            if(!panel_command(core,command))break;
        }
    }
}
