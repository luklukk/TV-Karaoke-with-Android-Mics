#pragma once
#include <algorithm>
#include <atomic>
#include <cmath>
#include <sstream>

// One output sample clock for both excitation and pre-mute return.
// Only the debug instrumentation runner can arm this. Never persist samples.
struct Probe {
    static constexpr int length=1200, count=24000;
    float chirp[length]{}, response[count]{};
    std::atomic<int> cursor{-1};
    bool silent=false;
    Probe(){
        for(int i=0;i<length;i++){
            double u=double(i)/length;
            chirp[i]=0.10*sin(M_PI*u)*sin(M_PI*u)*sin(2*M_PI*(800+2600*u)*i/48000);
        }
    }
    bool process(float* out,int n){
        int p=cursor.load();
        if(p<0 || p>=count)return false;
        for(int i=0;i<n;i++,p++){
            if(p>=count){out[i]=0;continue;}
            response[p]=out[i];
            out[i]=(!silent && p<length)?chirp[p]:0;
        }
        cursor.store(std::min(p,count));
        return true;
    }
    // In the wireless benchmark only generated samples reach the sender.
    // The input sample clock indexes both the injected chirp and its acoustic return.
    void inject(int16_t* audio,int n){
        int p=cursor.load();
        if(p<0 || p>=count){std::fill_n(audio,n,0);return;}
        for(int i=0;i<n;i++,p++){
            if(p<count)response[p]=audio[i]/32768.f;
            audio[i]=(!silent && p<length)?int16_t(32767.f*chirp[p]):0;
        }
        cursor.store(std::min(p,count));
    }
    // Called off the audio threads, after callback ownership has ended.
    std::string result(){
        if(cursor.load()!=count)return "incomplete";
        float correlation[count-length+1]{};
        double ref=0;
        for(float v:chirp)ref+=v*v;
        int peak=0;
        for(int j=0;j<=count-length;j++){
            float dot=0;
            for(int i=0;i<length;i++)dot+=response[j+i]*chirp[i];
            correlation[j]=std::abs(dot);
            if(correlation[j]>correlation[peak])peak=j;
        }
        double energy=0;
        float alternate=0;
        for(int i=0;i<length;i++)energy+=response[peak+i]*response[peak+i];
        for(int j=0;j<=count-length;j++)
            if(std::abs(j-peak)>96)alternate=std::max(alternate,correlation[j]);
        std::ostringstream s;
        s<<"frames "<<peak<<" score "<<correlation[peak]/sqrt(1e-30+energy*ref)
            <<" ratio "<<correlation[peak]/(alternate+1e-15f);
        std::fill_n(response,count,0.f);
        cursor.store(-1);
        return s.str();
    }
};
