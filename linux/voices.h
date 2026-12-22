#pragma once
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>

// Vocal leveling and voice effects at 48 kHz. Nothing here allocates or locks.
// Only the pitch shifter delays the voice, by a few milliseconds.

namespace roommic {

enum class Voice { Off, Chipmunk, Monster, Robot, Alien, Megaphone, Stadium, Choir, Tipsy };
inline constexpr int kVoices=9;

// Decaying feedback must not reach denormals, which are slow on the audio thread.
inline float settle(float v){return std::abs(v)<1e-12f ? 0.f : v;}

struct Biquad {
    float b0=1,b1=0,b2=0,a1=0,a2=0,s1=0,s2=0;
    enum Kind { Low, High, Band };
    Biquad()=default;
    Biquad(Kind kind,float hz,float q){
        const float w=6.2831853f*hz/48000, c=std::cos(w), alpha=std::sin(w)/(2*q), a0=1+alpha;
        if(kind==Band){ b0=alpha/a0; b2=-b0; }
        else{
            b1=(kind==Low ? 1-c : -1-c)/a0;
            b0=b2=std::abs(b1)/2;
        }
        a1=-2*c/a0; a2=(1-alpha)/a0;
    }
    float run(float x){
        const float y=b0*x+s1;
        s1=settle(b1*x-a1*y+s2);
        s2=settle(b2*x-a2*y);
        return y;
    }
    void clear(){s1=s2=0;}
};

struct History {
    static constexpr unsigned N=16384;
    float data[N]{};
    unsigned at=0;
    void push(float x){ at=(at+1)&(N-1); data[at]=x; }
    float back(unsigned delay) const {return data[(at-delay)&(N-1)];}
    float tap(float delay) const {
        delay=std::max(delay,0.f);
        const unsigned whole=unsigned(delay);
        const float a=back(whole);
        return a+(back(whole+1)-a)*(delay-whole);
    }
};

// Reads the history faster or slower than real time. When the read point gets too
// close or too far it jumps by whole pitch periods, found by correlation, so the
// voice stays smooth without the long window of a spectral shifter.
struct Shifter {
    static constexpr int kFade=144, kSpan=800, kShortest=96;
    float delay=400, old=0;
    int fading=0;

    float read(const History& voice,float ratio){
        const float drift=1-ratio;
        if(!fading){
            // The old read point keeps moving during the crossfade.
            const float nearest=4+kFade*std::max(0.f,-drift);
            if(delay<nearest) jump(voice,delay,1,std::max(kShortest,int(-drift*kFade)+1),kSpan);
            else if(delay>kSpan+24) jump(voice,delay,-1,kShortest,int(delay-nearest));
        }
        float out=voice.tap(delay);
        if(fading){
            out+=(voice.tap(old)-out)*float(fading)/kFade;
            old+=drift;
            --fading;
        }
        delay+=drift;
        return out;
    }

private:
    static float match(const History& voice,int from,int to){
        float both=0, power=1e-9f;
        for(int k=0;k<480;k+=4){
            const float a=voice.back(from+k), b=voice.back(to+k);
            both+=a*b;
            power+=b*b;
        }
        return both/std::sqrt(power);
    }
    void jump(const History& voice,float from,int way,int shortest,int longest){
        constexpr int kStep=3;
        const int base=int(from);
        float score[kSpan/kStep+1];
        float best=0;
        int count=0, pick=std::min(400,longest);
        for(int lag=shortest;lag<=longest;lag+=kStep)
            best=std::max(best,score[count++]=match(voice,base,base+way*lag));
        // Going back, the shortest good period keeps the delay low. Going forward, the longest does.
        for(int i=0;best>0 && i<count;i++) if(score[i]>=best*0.93f){
            pick=shortest+i*kStep;
            if(way>0){
                while(i+1<count && score[i+1]>score[i]) pick=shortest+ ++i*kStep;
                break;
            }
        }
        int exact=pick;
        float top=-1;
        for(int lag=std::max(shortest,pick-2);lag<=std::min(longest,pick+2);lag++){
            const float s=match(voice,base,base+way*lag);
            if(s>top){ top=s; exact=lag; }
        }
        old=from;
        delay=from+way*exact;
        fading=kFade;
    }
};

// One per mic. The control thread sets the atomics. The rest belongs to playback.
class Vocal {
public:
    std::atomic<int> effect{0}, amount{100};

    Vocal(){
        for(unsigned b=0;b<kBands;b++){
            const float hz=130*std::pow(58.f,b/float(kBands-1));
            const Biquad band(Biquad::Band,hz,4);
            for(auto* stage:{&hear[b][0],&hear[b][1],&speak[b][0],&speak[b][1]}) *stage=band;
        }
    }

    void reset(){
        rumble.clear();
        envelope=wet=0;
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
    static constexpr unsigned kBands=16, kCombs=6, kRoom=1664;
    static constexpr unsigned kCombSize[kCombs]{1215,1293,1390,1476,1548,1623};
    static constexpr unsigned kPassSize[2]{605,480};

    Biquad rumble{Biquad::High,90,0.7071f};
    float envelope=0,gain=kMakeup;

    int current=0;
    float wet=0,send=0,tone=0;
    History voice;
    std::array<Shifter,3> shift;
    std::array<float,4> phase{};
    unsigned noise=1;
    Biquad hear[kBands][2],speak[kBands][2];
    float band[kBands]{};
    Biquad horn[4]{{Biquad::High,550,0.9f},{Biquad::Low,2800,1.1f},
                   {Biquad::High,450,0.7f},{Biquad::Low,3400,0.7f}};
    Biquad dark{Biquad::Low,2600,0.7f};
    unsigned combAt[kCombs]{},passAt[2]{};
    float comb[kCombs][kRoom]{},damp[kCombs]{},pass[2][kRoom]{};

    // Phones deliver speech far below their peaks. Remove rumble, even out the
    // level and raise it. Ease off below -50 dBFS so an idle mic stays quiet.
    void level(float* audio,unsigned n){
        for(unsigned i=0;i<n;i++){
            audio[i]=rumble.run(audio[i]);
            const float peak=std::abs(audio[i]);
            envelope+=(peak-envelope)*(peak>envelope ? 0.0104f : 0.00017f); // 2 ms, 120 ms
        }
        const float db=20*std::log10(envelope+1e-6f);
        float change=12;
        if(db>-20) change-=(db+20)*(2.f/3); // 3:1
        if(db<-50) change-=std::min(12.f,-50-db);
        const float goal=std::pow(10.f,change/20), step=(goal-gain)/n;
        for(unsigned i=0;i<n;i++) audio[i]*=gain+=step;
    }

    void clearEffect(){
        voice={};
        shift={};
        phase={};
        for(unsigned b=0;b<kBands;b++) for(int s=0;s<2;s++){ hear[b][s].clear(); speak[b][s].clear(); }
        for(auto& f:horn) f.clear();
        dark.clear();
        std::fill_n(band,kBands,0.f);
        std::fill_n(&comb[0][0],kCombs*kRoom,0.f);
        std::fill_n(&pass[0][0],2*kRoom,0.f);
        std::fill_n(damp,kCombs,0.f);
        tone=send=0;
    }

    // 0 to 1 sawtooth.
    float saw(int i,float hz){
        phase[i]+=hz/48000;
        if(phase[i]>=1) phase[i]-=1;
        return phase[i];
    }
    float wave(int i,float hz){return std::sin(6.2831853f*saw(i,hz));}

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

    // The words shape a fixed buzzing chord, so every note comes out as the same machine.
    float robot(float x){
        noise=noise*1664525u+1013904223u;
        const float hiss=float(int(noise))/2147483648.f;
        const float buzz=saw(0,110)+0.7f*saw(1,165.4f)+0.5f*saw(2,220.7f)-1.1f+0.12f*hiss;
        float out=0;
        for(unsigned b=0;b<kBands;b++){
            const float heard=std::abs(hear[b][1].run(hear[b][0].run(x)));
            band[b]=settle(band[b]+(heard-band[b])*(heard>band[b] ? 0.02f : 0.0025f));
            out+=speak[b][1].run(speak[b][0].run(buzz))*band[b];
        }
        return out;
    }

    float voiced(float x){
        switch(Voice(current)){
            case Voice::Chipmunk: return shift[0].read(voice,1.7f);
            case Voice::Monster: {
                const float low=shift[0].read(voice,0.6f)+0.6f*shift[1].read(voice,0.45f);
                const float growl=std::tanh(3*low)*(0.8f+0.2f*wave(0,31));
                const float body=dark.run(growl)*0.55f;
                return body+0.12f*reverb(body,0.75f,0.5f);
            }
            case Voice::Robot: return 12*robot(x);
            case Voice::Alien: {
                const float bent=shift[0].read(voice,1.32f+0.13f*wave(0,6.5f));
                return bent*(0.35f+wave(1,140))*1.25f;
            }
            case Voice::Megaphone: {
                const float squeezed=horn[1].run(horn[0].run(x));
                const float loud=horn[3].run(horn[2].run(std::clamp(squeezed*9,-0.5f,0.5f)));
                return loud*0.62f;
            }
            case Voice::Stadium:
                return x*0.6f+tone*0.55f+0.16f*reverb(x+tone*0.5f,0.88f,0.25f);
            case Voice::Choir: {
                const float sung=0.55f*voice.tap(260+60*wave(0,0.7f))
                    +0.6f*shift[0].read(voice,0.5f)+0.5f*shift[1].read(voice,1.5f)
                    +0.35f*shift[2].read(voice,2.f);
                return x*0.55f+sung*0.7f+0.1f*reverb(sung,0.8f,0.35f);
            }
            case Voice::Tipsy:
                return shift[0].read(voice,1+0.13f*wave(0,0.6f)+0.06f*wave(1,1.7f));
            case Voice::Off: break;
        }
        return x;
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
            float store=x;
            if(current==int(Voice::Stadium)){
                // 330 ms, darker each repeat
                tone=settle(tone+(voice.back(15840)-tone)*0.3f);
                store+=tone*0.5f;
            }
            voice.push(store);
            audio[i]=dry+(voiced(x)-dry)*wet;
        }
    }
};
} // namespace roommic
