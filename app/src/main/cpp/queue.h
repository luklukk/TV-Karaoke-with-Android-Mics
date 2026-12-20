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
    void mix(float* dst,unsigned n,unsigned target){
        unsigned r=read.load(), have=write.load()-r;
        target=std::max(target,n);
        if(have>target+std::max(n*3,960u)){
            skipped+=have-target;
            r+=have-target;
            have=target;
            gain=0;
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
