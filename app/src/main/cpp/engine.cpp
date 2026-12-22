#include "queue.h"
#include "vocal.h"
#include <aaudio/AAudio.h>
#include <jni.h>
#include <sstream>
#include <time.h>

struct Timing {
    int64_t previous=0;
    std::atomic<int> gap{0}, frames{0};
    void tick(int n){
        timespec t;
        clock_gettime(CLOCK_MONOTONIC,&t);
        int64_t now=t.tv_sec*1000000LL+t.tv_nsec/1000;
        if(previous) gap=int(now-previous);
        previous=now;
        frames=n;
    }
};
#ifndef NDEBUG
#include "probe.h"
#endif
struct Engine {
#ifndef NDEBUG
    Probe probe;
#endif
    AAudioStream *input=nullptr,*output=nullptr;
    Queue queue[2];
    Timing inTime,outTime;
    int mode=0;
    std::atomic<int> error{0}, target{480};
    std::atomic<float> inputGain{1},master{0};
    float ramp=0;
    Limiter inLimit,outLimit;

    static void failed(AAudioStream*,void* p,aaudio_result_t code){
        static_cast<Engine*>(p)->error=code;
    }
    static aaudio_data_callback_result_t capture(AAudioStream*,void* p,void* audio,int32_t n){
        auto& e=*static_cast<Engine*>(p);
        e.inTime.tick(n);
#ifndef NDEBUG
        if(e.mode==4){
            auto* samples=static_cast<int16_t*>(audio);
            e.probe.inject(samples,n);
            e.queue[0].push(samples,n,1);
            return AAUDIO_CALLBACK_RESULT_CONTINUE;
        }
#endif
        float scale=e.inputGain.load();
        if(e.mode==1 && !e.master.load()) scale=0;
        // Boost into a limiter so a loud note is held, not chopped. Report a clip
        // only when the phone's own input is full, because no gain setting fixes that.
        const auto* in=static_cast<const int16_t*>(audio);
        bool full=false;
        for(int done=0;done<n;){
            int16_t out[480];
            const int count=std::min(n-done,480);
            for(int i=0;i<count;i++){
                const int x=in[done+i];
                full|=std::abs(x)>=32760;
                out[i]=int16_t(e.inLimit.process(x*scale,31128.f)); // -0.45 dBFS
            }
            e.queue[0].push(out,count,1);
            done+=count;
        }
        if(full && scale) e.queue[0].peak=32768;
        return AAUDIO_CALLBACK_RESULT_CONTINUE;
    }
    static aaudio_data_callback_result_t render(AAudioStream*,void* p,void* audio,int32_t n){
        auto& e=*static_cast<Engine*>(p);
        e.outTime.tick(n);
        float* out=static_cast<float*>(audio);
        std::fill_n(out,n,0.f);
        for(int c=0;c<(e.mode==2?2:1);c++) e.queue[c].mix(out,n,e.target.load(),e.mode==2);
        float goal=e.master.load();
#ifndef NDEBUG
        if(e.mode==0 && goal==0 && e.probe.process(out,n)){
            return AAUDIO_CALLBACK_RESULT_CONTINUE;
        }
#endif
        for(int i=0;i<n;i++){
            e.ramp+=std::clamp(goal-e.ramp,-0.004f,0.004f);
            out[i]=e.outLimit.process(out[i]*e.ramp,0.89f); // -1 dBFS, zero lookahead
        }
        return AAUDIO_CALLBACK_RESULT_CONTINUE;
    }
    int open(bool mic,int device,int preset,bool exclusive,int bursts){
        AAudioStreamBuilder* b=nullptr;
        int rc=AAudio_createStreamBuilder(&b);
        if(rc<0) return rc;
        AAudioStreamBuilder_setDirection(b,mic?AAUDIO_DIRECTION_INPUT:AAUDIO_DIRECTION_OUTPUT);
        AAudioStreamBuilder_setDeviceId(b,device);
        AAudioStreamBuilder_setFormat(b,mic?AAUDIO_FORMAT_PCM_I16:AAUDIO_FORMAT_PCM_FLOAT);
        AAudioStreamBuilder_setChannelCount(b,1);
        AAudioStreamBuilder_setSampleRate(b,48000);
        AAudioStreamBuilder_setPerformanceMode(b,AAUDIO_PERFORMANCE_MODE_LOW_LATENCY);
        AAudioStreamBuilder_setSharingMode(b,exclusive?AAUDIO_SHARING_MODE_EXCLUSIVE:AAUDIO_SHARING_MODE_SHARED);
        if(mic) AAudioStreamBuilder_setInputPreset(b,preset);
        else AAudioStreamBuilder_setUsage(b,mode==2 ? AAUDIO_USAGE_GAME : AAUDIO_USAGE_MEDIA);
        AAudioStreamBuilder_setDataCallback(b,mic?capture:render,this);
        AAudioStreamBuilder_setErrorCallback(b,failed,this);
        auto& stream=mic?input:output;
        rc=AAudioStreamBuilder_openStream(b,&stream);
        AAudioStreamBuilder_delete(b);
        if(rc<0) return exclusive?open(mic,device,preset,false,bursts):rc;
        if(AAudioStream_getSampleRate(stream)!=48000 || AAudioStream_getChannelCount(stream)!=1)
            return AAUDIO_ERROR_INVALID_FORMAT;
        AAudioStream_setBufferSizeInFrames(stream,bursts*AAudioStream_getFramesPerBurst(stream));
        return AAudioStream_requestStart(stream);
    }
    ~Engine(){
        for(auto s:{input,output}) if(s){
            AAudioStream_requestStop(s);
            AAudioStream_close(s);
        }
    }
};
// Lifecycle serialized on main thread. Link worker exits before destruction.
static Engine* engine=nullptr;
#define API extern "C" JNIEXPORT
#define FN(name) Java_dev_roommic_Audio_##name
API jint FN(start)(JNIEnv*,jobject,jint mode,jint mic,jint sink,jint preset,jint bursts,jint target,jboolean exclusive){
    auto e=engine=new Engine;
    e->mode=mode;
    e->target=target;
    int rc=0;
    if(mode==0 || mode==2) rc=e->open(false,sink,preset,exclusive && mode==0,bursts);
    if(rc>=0 && (mode==0 || mode==1 || mode==4)) rc=e->open(true,mic,preset,exclusive,bursts);
    return rc;
}
API void FN(stop)(JNIEnv*,jobject){delete engine;engine=nullptr;}
API void FN(control)(JNIEnv*,jobject,jfloat master,jfloat gain,jfloat a,jfloat b,jint target){
    if(!engine)return;
    engine->master=master;
    engine->inputGain=gain;
    engine->queue[0].level=a;
    engine->queue[1].level=b;
    engine->target=target;
}
API jint FN(pull)(JNIEnv* env,jobject,jshortArray arr){
    int n=env->GetArrayLength(arr);
    int16_t temp[480];
    if(n>480 || !engine->queue[0].pop(temp,n))return 0;
    env->SetShortArrayRegion(arr,0,n,temp);
    return n;
}
API void FN(push)(JNIEnv* env,jobject,jint channel,jshortArray arr){
    int n=env->GetArrayLength(arr);
    int16_t temp[480];
    if(n>480 || unsigned(channel)>1)return;
    env->GetShortArrayRegion(arr,0,n,temp);
    engine->queue[channel].push(temp,n,1);
}
API jint FN(error)(JNIEnv*,jobject){return engine?engine->error.load():0;}
API jstring FN(stats)(JNIEnv* env,jobject,jintArray meters){
    std::ostringstream s;
    if(engine){
        for(auto stream:{engine->input,engine->output}) if(stream){
            bool in=stream==engine->input;
            auto& t=in?engine->inTime:engine->outTime;
            s<<(in?"IN ":"OUT ")<<AAudioStream_getSampleRate(stream)<<" Hz  device "<<AAudioStream_getDeviceId(stream)
             <<(AAudioStream_getSharingMode(stream)?" shared":" exclusive")
             <<(AAudioStream_getPerformanceMode(stream)==AAUDIO_PERFORMANCE_MODE_LOW_LATENCY?" low latency":" normal")
             <<"\nbuffer "<<AAudioStream_getBufferSizeInFrames(stream)<<"/"<<AAudioStream_getBufferCapacityInFrames(stream)
             <<" frames  burst "<<AAudioStream_getFramesPerBurst(stream)<<"  xruns "<<AAudioStream_getXRunCount(stream)
             <<"\ncallback "<<t.frames.load()<<" frames  gap "<<t.gap.load()<<" us\n";
            // Project the app-side frame counter onto the audio endpoint clock.
            // This excludes downstream TV, DAC and acoustic propagation.
            int64_t pos=0,stamp=0;
            if(AAudioStream_getTimestamp(stream,CLOCK_MONOTONIC,&pos,&stamp)==AAUDIO_OK && stamp>0){
                int64_t cursor=in?AAudioStream_getFramesRead(stream):AAudioStream_getFramesWritten(stream);
                timespec now;
                clock_gettime(CLOCK_MONOTONIC,&now);
                double delta=(cursor-pos)/48.0-(now.tv_sec*1000000000LL+now.tv_nsec-stamp)/1e6;
                double estimate=in?-delta:delta;
                if(estimate>=0 && estimate<2000)
                    s<<"Endpoint estimate "<<std::round(estimate*10)/10<<" ms (excludes TV)\n";
                else s<<"Endpoint estimate unavailable\n";
            }else s<<"No endpoint timestamp\n";
        }
        for(int i=0;i<((engine->mode==2 || engine->mode==3)?2:1);i++){
            auto& q=engine->queue[i];
            jint peak=q.peak.exchange(0);
            env->SetIntArrayRegion(meters,i,1,&peak);
            s<<"#"<<i+1<<" queue "<<q.depth()/48.f<<" ms  empty "<<q.starve.load()
             <<"  full "<<q.overflow.load()<<"  skipped "<<q.skipped.load()<<" frames";
            if(engine->mode!=1 && engine->mode!=4)s<<"  trim "<<q.correction.load()<<" ppm";
            s<<"\n";
        }
    }
    return env->NewStringUTF(s.str().c_str());
}
API jint FN(outputId)(JNIEnv*,jobject){
    return engine && engine->output ? AAudioStream_getDeviceId(engine->output) : 0;
}
API void FN(resize)(JNIEnv*,jobject,jint bursts){
    if(!engine)return;
    for(auto stream:{engine->input,engine->output})if(stream)
        AAudioStream_setBufferSizeInFrames(stream,bursts*AAudioStream_getFramesPerBurst(stream));
}

#ifndef NDEBUG
API jboolean Java_dev_roommic_LocalBench_arm(JNIEnv*,jobject,jboolean silent){
    if(!engine || (engine->mode!=0 && engine->mode!=4) || engine->master.load()!=0 || engine->probe.cursor.load()!=-1)return false;
    engine->probe.silent=silent;
    engine->probe.cursor.store(0);
    return true;
}
API jstring Java_dev_roommic_LocalBench_result(JNIEnv* env,jobject){
    return env->NewStringUTF(engine?engine->probe.result().c_str():"stopped");
}
#endif
