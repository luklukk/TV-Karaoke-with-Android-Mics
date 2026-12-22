// Level, distortion and effect checks through the same mixer the speakers get.
#include "../linux/panel.h"
#include <cassert>
#include <chrono>
#include <cstdio>
#include <functional>
#include <memory>
#include <vector>
using namespace roommic;
constexpr unsigned kBlock=96;
constexpr double kStep=2*3.14159265358979/48000;
using Source=std::function<float(unsigned)>;

static void feed(ReceiverCore& core,int mic,const Source& source,unsigned at){
    int16_t pcm[kBlock];
    for(unsigned i=0;i<kBlock;i++) pcm[i]=int16_t(std::clamp(source(at+i),-1.f,1.f)*32767);
    core.channel(mic).queue.push(pcm,kBlock,1);
}

struct Rig {
    ReceiverCore core;
    unsigned at=0;
    Rig(float master,float gain,int mics=1){
        uint8_t key[16]{};
        assert(core.init(key,4,master));
        core.set_master_live(true);
        for(int m=0;m<mics;m++){
            core.channel(m).assign(m+1,1,1,kBlock,0);
            core.set_channel_gain(m,gain);
        }
        this->mics=mics;
    }
    std::vector<float> run(const Source& source,float seconds){
        std::vector<float> out;
        for(unsigned end=at+unsigned(seconds*48000);at<end;at+=kBlock){
            for(int m=0;m<mics;m++) feed(core,m,source,at);
            float stereo[kBlock*2];
            core.render(stereo,kBlock);
            for(unsigned i=0;i<kBlock;i++){
                assert(std::isfinite(stereo[2*i]) && std::abs(stereo[2*i])<=kCeiling+1e-4f);
                out.push_back(stereo[2*i]);
            }
        }
        return out;
    }
    int mics;
};

static double rms(const std::vector<float>& v,size_t from=0,size_t to=SIZE_MAX){
    double sum=0;
    to=std::min(to,v.size());
    for(size_t i=from;i<to;i++) sum+=v[i]*v[i];
    return std::sqrt(sum/(to-from));
}
static double db(double v){return 20*std::log10(v+1e-9);}
// Energy outside the fundamental, in percent.
static double distortion(const std::vector<float>& v,double hz,size_t from=0,size_t count=48000){
    if(!from) from=v.size()-count;
    double s=0,c=0;
    for(size_t i=from;i<from+count;i++){ s+=v[i]*std::sin(kStep*hz*i); c+=v[i]*std::cos(kStep*hz*i); }
    s/=count/2; c/=count/2;
    double rest=0;
    for(size_t i=from;i<from+count;i++){
        const double e=v[i]-s*std::sin(kStep*hz*i)-c*std::cos(kStep*hz*i);
        rest+=e*e;
    }
    return 100*std::sqrt(rest/count)/std::hypot(s,c)*std::sqrt(2);
}
static Source sine(float level,double hz=500){
    return [=](unsigned i){return level*float(std::sin(kStep*hz*i));};
}
// Pulses through a vocal-tract-like decay, with words and pauses. Peaks well above RMS.
static float voice(unsigned i){
    const double t=i/48000.0, glottal=std::fmod(t*160,1.0);
    const double word=std::max(0.0,std::sin(2*3.14159265*2.1*t));
    return float(0.5*word*std::exp(-7*glottal)*std::sin(2*3.14159265*4.4*glottal));
}

// How much later the energy of short sung notes arrives, averaged over many notes.
static double delay(int effect){
    double when[2]{};
    for(int wet=0;wet<2;wet++){
        auto vocal=std::make_unique<Vocal>();
        vocal->effect=wet ? effect : 0;
        double energy=0;
        for(unsigned i=0;i<48000*12;i+=96){
            float audio[96];
            for(unsigned k=0;k<96;k++){
                const unsigned t=i+k, inside=t%24000;
                audio[k]=inside<4800 ? voice(t%2400+4800)*float(std::sin(kStep*5*inside)) : 0;
            }
            vocal->process(audio,96);
            // Echoes and reverb follow the note, so stop listening soon after it.
            for(unsigned k=0;k<96;k++) if(i>=48000 && (i+k)%24000<6000){
                when[wet]+=double((i+k)%24000)*audio[k]*audio[k];
                energy+=audio[k]*audio[k];
            }
        }
        when[wet]/=energy;
    }
    return (when[1]-when[0])/48;
}

int main(){
    setvbuf(stdout,nullptr,_IONBF,0);
    // A loud mic at full faders. The previous x/(1+|x|) curve is the comparison.
    auto loud=sine(0.9f);
    std::vector<float> before;
    for(unsigned i=0;i<96000;i++){ const float v=loud(i); before.push_back(v/(1+std::abs(v))); }
    const auto after=Rig(1,1).run(loud,2);
    const double tail=rms(after,48000);
    printf("500 Hz at -1 dBFS: was %.1f dB with %.2f%% distortion, now %.1f dB with %.2f%%\n",
           db(rms(before)),distortion(before,500),db(tail),distortion(after,500));
    assert(tail>rms(before)*1.3 && distortion(after,500)<1 && distortion(before,500)>3);

    // Speech at the starting fader positions and with both faders up.
    for(auto [master,gain]:{std::pair{.25f,.75f},{1.f,1.f}}){
        double was=0;
        for(unsigned i=0;i<4*48000;i++){ float v=voice(i)*gain*master; v/=1+std::abs(v); was+=v*v; }
        const double now=rms(Rig(master,gain).run(voice,4));
        was=std::sqrt(was/(4*48000));
        printf("Voice at master %.0f%%, gain %.0f%%: was %.1f dB, now %.1f dB\n",master*100,gain*100,db(was),db(now));
        assert(now>was*2);
    }
    // Four loud singers stay under the ceiling, checked for every sample in run().
    Rig(1,1.5f,4).run(sine(1),1);
    // An idle mic's hiss is not raised much.
    const double hiss=0.0005/std::sqrt(2);
    assert(rms(Rig(1,1).run(sine(0.0005f,2000),2),48000)<hiss*1.5);

    const char* names[]{"off","chipmunk","monster","robot","alien","megaphone","stadium","choir","tipsy"};
    const auto plain=Rig(0.5f,0.75f).run(voice,4);
    for(int effect=0;effect<kVoices;effect++){
        Rig rig(0.5f,0.75f);
        rig.core.set_channel_effect(0,effect,100);
        const auto sung=rig.run(voice,4);
        double changed=0;
        for(size_t i=0;i<sung.size();i++) changed+=std::pow(sung[i]-plain[i],2);
        const auto ring=rig.run([](unsigned){return 0.f;},8);
        // Time until the ringing is 40 dB below the singing.
        size_t end=0;
        for(size_t i=0;i+480<=ring.size();i+=480) if(rms(ring,i,i+480)>rms(sung)*0.01) end=i+480;
        const double loudness=db(rms(sung)/rms(plain)), late=delay(effect);
        printf("%-9s %+.1f dB against the plain voice, %.1f ms late, rings %.2f s\n",
               names[effect],loudness,late,end/48000.0);
        assert(rms(ring,7*48000)<1e-5 && std::abs(loudness)<4 && late<20);
        if(!effect) assert(changed==0 && late==0);
        else assert(std::sqrt(changed/sung.size())>rms(plain)*0.5);
    }

    // The shifted voices land on the right note.
    for(auto [effect,ratio]:{std::pair{Voice::Chipmunk,1.7},{Voice::Off,1.0}}){
        Rig rig(0.5f,0.75f);
        rig.core.set_channel_effect(0,int(effect),100);
        const auto out=rig.run(sine(0.3f,220),2);
        // Average 100 ms windows: jumps between periods let the phase wander slowly.
        double off=0;
        for(int w=0;w<10;w++) off+=distortion(out,220*ratio,48000+w*4800,4800)/10;
        printf("220 Hz sung through %s: %.1f%% away from a pure %.0f Hz\n",names[int(effect)],off,220*ratio);
        assert(off<12);
    }

    // Noise has no pitch to follow. No read may leave the history or blow up.
    for(int effect=0;effect<kVoices;effect++){
        auto vocal=std::make_unique<Vocal>();
        vocal->effect=effect;
        unsigned seed=7;
        for(int block=0;block<2000;block++){
            float audio[96];
            for(float& x:audio) x=float(int(seed=seed*1664525u+1013904223u))/2147483648.f*0.5f;
            vocal->process(audio,96);
            for(float x:audio) assert(std::abs(x)<6);
        }
    }

    // Muting stops the tail too, and a new singer never hears the last one's echo.
    Rig next(1,1);
    next.core.set_channel_effect(0,int(Voice::Stadium),100);
    next.run(voice,2);
    next.core.set_channel_muted(0,true);
    assert(rms(next.run(voice,1),4800)==0);
    next.core.channel(0).assign(9,1,1,kBlock,0);
    assert(rms(next.run([](unsigned){return 0.f;},1))==0);
    assert(next.core.channel(0).vocal.effect==int(Voice::Stadium));

    // Switching while singing must not click: no jump beyond what the voice itself has.
    Rig sweep(0.4f,0.75f);
    sweep.run(sine(0.3f,200),1);
    float jump=0;
    // Megaphone, Monster, Robot and Alien have sharp edges of their own.
    const Voice smooth[]{Voice::Off,Voice::Chipmunk,Voice::Stadium,Voice::Choir,Voice::Tipsy};
    for(int i=0;i<15;i++){
        sweep.core.set_channel_effect(0,int(smooth[i%5]),100);
        const auto part=sweep.run(sine(0.3f,200),0.25f);
        for(size_t k=1;k<part.size();k++) jump=std::max(jump,std::abs(part[k]-part[k-1]));
    }
    printf("Largest step while switching effects %.4f\n",jump);
    assert(jump<0.03f);

    panel_command(sweep.core,"e 2 3 60");
    panel_command(sweep.core,"e 2 9 10");
    panel_command(sweep.core,"e 2 3 101");
    assert(panel_snapshot(sweep.core,{"streaming",96,0,0,1},0).find("\"effect\":3,\"amount\":60")!=std::string::npos);

    Rig busy(1,1,4);
    for(int m=0;m<4;m++) busy.core.set_channel_effect(m,int(Voice::Choir),100);
    const auto start=std::chrono::steady_clock::now();
    busy.run(voice,10);
    const double ms=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
    printf("Four clone choirs use %.2f%% of one core\n",ms/100);
    puts("Vocal level and effect tests passed");
}
