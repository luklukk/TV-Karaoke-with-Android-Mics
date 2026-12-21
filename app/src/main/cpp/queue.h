#pragma once
#include <atomic>
#include <algorithm>
#include <cmath>
#include <cstdint>

// One producer and one consumer per queue. Only the consumer skips stale frames.
struct Queue {
    static constexpr unsigned N=16384, mask=N-1;
    float data[N]{};
    std::atomic<unsigned> write{0}, read{0}, overflow{0}, starve{0}, skipped{0};
    std::atomic<int> peak{0}, correction{0};
    std::atomic<float> level{1};
    bool playing=false;
    float fraction=0, last=0, gain=0, average=0;

    unsigned depth() const {
        auto r=read.load();
        return std::min(N,write.load()-r);
    }
    void push(const int16_t* src,int n,float scale) {
        unsigned w=write.load();
        if(w-read.load()+n>N){ ++overflow; return; }
        int p=0;
        for(int i=0;i<n;i++){
            float v=src[i]*scale;
            p=std::max(p,int(std::abs(v)));
            data[(w+i)&mask]=std::clamp(v/32768.f,-1.f,1.f);
        }
        if(p>peak.load()) peak=p;
        write.store(w+n);
    }
    int pop(int16_t* dst,unsigned n){
        unsigned r=read.load(), have=write.load()-r;
        if(have<n) return 0;
        if(have>std::max(1440u,n*4)){
            skipped+=have-n;
            r+=have-n;
        }
        for(unsigned i=0;i<n;i++) dst[i]=int16_t(data[(r+i)&mask]*32767);
        read.store(r+n);
        return n;
    }
    void mix(float* dst,unsigned n,unsigned target,bool network=false){
        mixUntil(dst,n,target,network,write.load());
    }
    // Consumer only. The producer may already be appending the next singer.
    void restartAt(unsigned boundary) {
        read.store(boundary);
        playing=false;
        fraction=last=gain=average=0;
        correction=0;
    }
    void mixUntil(float* dst,unsigned n,unsigned target,bool network,unsigned end){
        unsigned r=read.load(), have=end-r;
        target=std::max(target,n);
        // A delayed Wi-Fi burst can leave an entire stale queue after an
        // underrun. While silent, restart at the newest target window.
        // During playback keep one callback of margin for packet phasing.
        unsigned overlap=0, oldRead=r;
        const unsigned slack=network ? (playing ? std::max(n,480u) : 0u)
                                     : std::max(n*3,960u);
        if(have>target+slack){
            const unsigned keep=target+(network && playing ? slack/2 : 0u);
            skipped+=have-keep;
            r+=have-keep;
            have=keep;
            if(network && playing)overlap=std::min(96u,n);
            else gain=0;
            average=0;
        }
        if(!playing && have>=target){
            playing=true;
            average=0;
            fraction=0;
        }
        average+=0.01f*(float(have)-target-average);
        int ppm=playing?int(std::clamp(average*3.f,-1500.f,1500.f)):0;
        correction=ppm;
        float step=1+ppm*1e-6f, volume=level.load();
        for(unsigned i=0;i<n;i++){
            if(playing && have<1u+unsigned(fraction+step>=2)){
                ++starve;
                playing=false;
            }
            if(playing){
                float a=data[r&mask], b=have>1?data[(r+1)&mask]:a;
                last=a+(b-a)*fraction;
                if(i<overlap){
                    float old=data[(oldRead+i)&mask];
                    last=old+(last-old)*float(i+1)/overlap;
                }
                fraction+=step;
                unsigned advance=unsigned(fraction);
                fraction-=advance;
                r+=advance;
                have-=advance;
            }else last*=0.96f;
            gain+=std::clamp(volume-gain,-0.005f,0.005f);
            dst[i]+=gain*last;
        }
        read.store(r);
    }
};
static_assert(std::atomic<float>::is_always_lock_free);
