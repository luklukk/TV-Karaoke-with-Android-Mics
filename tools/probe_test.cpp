#include "../app/src/main/cpp/probe.h"
#include <cassert>
int main(){
    Probe p;
    float block[96]{};
    assert(!p.process(block,96));
    p.cursor.store(0);
    for(int t=0;t<Probe::count;t+=96){
        for(int i=0;i<96;i++){
            int j=t+i-1717;
            block[i]=j>=0 && j<Probe::length ? -p.chirp[j]*0.3f : 0.f;
        }
        assert(p.process(block,96));
    }
    assert(!p.process(block,96));
    assert(p.result().find("frames 1717 ")==0);
    p.silent=true;
    p.cursor.store(0);
    std::fill_n(block,96,0.5f);
    assert(p.process(block,96));
    for(float x:block)assert(x==0.f);
    Probe network;
    int16_t pcm[96];
    std::fill_n(pcm,96,18432);
    network.inject(pcm,96);
    for(auto v:pcm)assert(v==0);
    network.cursor=0;
    for(int t=0;t<Probe::count;t+=96){
        for(int i=0;i<96;i++){
            int j=t+i-7777;
            pcm[i]=j>=0 && j<Probe::length ? int16_t(network.chirp[j]*4096) : 0;
        }
        network.inject(pcm,96);
        for(int i=0;i<96;i++)if(t+i>=Probe::length)assert(pcm[i]==0);
    }
    assert(network.result().find("frames 7777 ")==0);
}
