#ifndef NDEBUG
#include <aaudio/AAudio.h>
#include <jni.h>
#include <cstring>
#include <sstream>
#include <time.h>
#include <unistd.h>

// Run on the instrumentation thread. No capture, network, or audible samples.
static aaudio_data_callback_result_t silence(AAudioStream*,void* stride,void* dst,int32_t n){
    memset(dst,0,n * *static_cast<int*>(stride));
    return AAUDIO_CALLBACK_RESULT_CONTINUE;
}
extern "C" JNIEXPORT jstring Java_dev_roommic_OutputTest_measure(
        JNIEnv* env,jobject,jboolean exclusive,jboolean game,jint channels,jboolean integer){
    AAudioStreamBuilder* b=nullptr;
    if(AAudio_createStreamBuilder(&b)!=AAUDIO_OK)return env->NewStringUTF("builder failed");
    AAudioStreamBuilder_setSampleRate(b,48000);
    AAudioStreamBuilder_setChannelCount(b,channels);
    AAudioStreamBuilder_setFormat(b,integer?AAUDIO_FORMAT_PCM_I16:AAUDIO_FORMAT_PCM_FLOAT);
    AAudioStreamBuilder_setUsage(b,game?AAUDIO_USAGE_GAME:AAUDIO_USAGE_MEDIA);
    AAudioStreamBuilder_setSharingMode(b,exclusive?AAUDIO_SHARING_MODE_EXCLUSIVE:AAUDIO_SHARING_MODE_SHARED);
    AAudioStreamBuilder_setPerformanceMode(b,AAUDIO_PERFORMANCE_MODE_LOW_LATENCY);
    int stride=channels*(integer?2:4);
    AAudioStreamBuilder_setDataCallback(b,silence,&stride);
    AAudioStream* stream=nullptr;
    auto rc=AAudioStreamBuilder_openStream(b,&stream);
    AAudioStreamBuilder_delete(b);
    if(rc<0)return env->NewStringUTF(AAudio_convertResultToText(rc));
    int burst=AAudioStream_getFramesPerBurst(stream);
    AAudioStream_setBufferSizeInFrames(stream,burst);
    std::ostringstream s;
    s<<"device="<<AAudioStream_getDeviceId(stream)<<" actual="
     <<(AAudioStream_getSharingMode(stream)==AAUDIO_SHARING_MODE_EXCLUSIVE?"exclusive":"shared")
     <<" burst="<<burst<<" buffer="<<AAudioStream_getBufferSizeInFrames(stream);
    if(AAudioStream_requestStart(stream)==AAUDIO_OK){
        usleep(550000);
        s<<" ms=";
        for(int i=0;i<24;i++){
            usleep(37000);
            int64_t frame=0,stamp=0;
            if(AAudioStream_getTimestamp(stream,CLOCK_MONOTONIC,&frame,&stamp)!=AAUDIO_OK)continue;
            auto written=AAudioStream_getFramesWritten(stream);
            timespec t;
            clock_gettime(CLOCK_MONOTONIC,&t);
            auto dt=t.tv_sec*1000000000LL+t.tv_nsec-stamp;
            s<<(written-frame)/48.0-dt/1e6<<",";
        }
        s<<" xruns="<<AAudioStream_getXRunCount(stream);
        AAudioStream_requestStop(stream);
    }else s<<" start failed";
    AAudioStream_close(stream);
    return env->NewStringUTF(s.str().c_str());
}
#endif
