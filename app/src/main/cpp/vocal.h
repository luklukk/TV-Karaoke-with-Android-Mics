#pragma once
#include <algorithm>
#include <atomic>
#include <cmath>

// Vocal processing at 48 kHz. Nothing here delays the dry voice, allocates or locks.

// Instant attack, smooth release. Clean below the ceiling, unlike a waveshaper.
struct Limiter {
    float gain=1;
    float process(float x,float ceiling){
        const float level=std::abs(x);
        const float allowed=level>ceiling ? ceiling/level : 1.f;
        gain=std::min(allowed,gain+(1-gain)*0.00014f); // 150 ms
        return x*gain;
    }
};

enum class Effect { Off, Room, Hall, Echo, Double };
inline constexpr int kEffects=5;

// One per mic. The control thread sets the atomics. The rest belongs to playback.
struct Vocal {
    std::atomic<int> effect{0}, amount{35};

    void reset(){
        x1=x2=y1=y2=envelope=wet=0;
        gain=kMakeup;
        clearEffect();
    }

    void process(float* audio,unsigned n){
        for(unsigned done=0;done<n;){
            const unsigned block=std::min(n-done,16u);
            level(audio+done,block);
            addEffect(audio+done,block);
            done+=block;
        }
    }

private:
    static constexpr float kMakeup=3.98f; // 12 dB
    static constexpr unsigned kLine=16384, kCombs=6, kRoom=1664;
    static constexpr unsigned kCombSize[kCombs]{1215,1293,1390,1476,1548,1623};
    static constexpr unsigned kPassSize[2]{605,480};

    float x1=0,x2=0,y1=0,y2=0,envelope=0,gain=kMakeup;
    int current=0;
    float wet=0,send=0,tone=0,phase=0;
    unsigned at=0,combAt[kCombs]{},passAt[2]{};
    float line[kLine]{},comb[kCombs][kRoom]{},damp[kCombs]{},pass[2][kRoom]{};

    // Decaying feedback must not reach denormals, which are slow on the audio thread.
    static float settle(float v){return std::abs(v)<1e-12f ? 0.f : v;}

    // Phones deliver speech far below their peaks. Remove rumble, even out the
    // level and raise it. Ease off below -50 dBFS so an idle mic stays quiet.
    void level(float* audio,unsigned n){
        for(unsigned i=0;i<n;i++){
            // 90 Hz Butterworth high-pass
            const float x=audio[i];
            const float y=settle(0.99170f*(x-2*x1+x2)+1.98334f*y1-0.98348f*y2);
            x2=x1; x1=x; y2=y1; y1=y;
            const float peak=std::abs(y);
            envelope+=(peak-envelope)*(peak>envelope ? 0.0104f : 0.00017f); // 2 ms, 120 ms
            audio[i]=y;
        }
        const float db=20*std::log10(envelope+1e-6f);
        float change=12;
        if(db>-20) change-=(db+20)*(2.f/3); // 3:1
        if(db<-50) change-=std::min(12.f,-50-db);
        const float goal=std::pow(10.f,change/20), step=(goal-gain)/n;
        for(unsigned i=0;i<n;i++) audio[i]*=gain+=step;
    }

    void clearEffect(){
        std::fill_n(line,kLine,0.f);
        std::fill_n(&comb[0][0],kCombs*kRoom,0.f);
        std::fill_n(&pass[0][0],2*kRoom,0.f);
        std::fill_n(damp,kCombs,0.f);
        tone=send=0;
    }

    float tap(float delay) const {
        const unsigned whole=unsigned(delay);
        const float part=delay-whole;
        const float a=line[(at-whole)&(kLine-1)], b=line[(at-whole-1)&(kLine-1)];
        return a+(b-a)*part;
    }

    float reverb(float x,float feedback,float damping){
        float sum=0;
        for(unsigned c=0;c<kCombs;c++){
            float& cell=comb[c][combAt[c]];
            const float out=cell;
            damp[c]=settle(out+(damp[c]-out)*damping);
            cell=settle(x+damp[c]*feedback);
            if(++combAt[c]==kCombSize[c]) combAt[c]=0;
            sum+=c&1 ? -out : out;
        }
        for(unsigned p=0;p<2;p++){
            float& cell=pass[p][passAt[p]];
            const float out=cell-0.5f*sum;
            cell=settle(sum+0.5f*out);
            if(++passAt[p]==kPassSize[p]) passAt[p]=0;
            sum=out;
        }
        return sum;
    }

    void addEffect(float* audio,unsigned n){
        const int wanted=effect.load();
        if(wanted!=current && wet==0){
            clearEffect();
            current=wanted;
        }
        if(!current) return;
        const float goal=wanted==current ? amount.load()/100.f : 0.f;
        for(unsigned i=0;i<n;i++){
            wet+=std::clamp(goal-wet,-0.0005f,0.0005f);
            // Fade into the empty effect too, or its first repeat starts with a click.
            send+=std::min(1-send,0.0005f);
            const float dry=audio[i], x=dry*send;
            float out=0, store=x;
            switch(Effect(current)){
                case Effect::Room: out=reverb(x,0.70f,0.40f)*0.36f; break;
                case Effect::Hall: out=reverb(tap(1200),0.86f,0.28f)*0.26f; break;
                case Effect::Echo:
                    tone=settle(tone+(tap(13440)-tone)*0.35f); // 280 ms, darker each repeat
                    out=tone*0.8f;
                    store=x+tone*0.42f;
                    break;
                case Effect::Double:
                    phase+=0.6f/48000;
                    if(phase>=1) phase-=1;
                    out=0.6f*(tap(816+96*std::sin(6.2831853f*phase))
                             +tap(1248+96*std::cos(6.2831853f*phase)));
                    break;
                case Effect::Off: break;
            }
            at=(at+1)&(kLine-1);
            line[at]=store;
            audio[i]=dry+out*wet;
        }
    }
};
