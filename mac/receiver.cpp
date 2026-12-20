// Single-channel comparison receiver. Use a private LAN and a fresh room key per run.
#include "../app/src/main/cpp/queue.h"
#include <AudioToolbox/AudioToolbox.h>
#include <CoreAudio/HostTime.h>
#include <openssl/evp.h>
#include <openssl/rand.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <poll.h>
#include <cstdio>
#include <cstring>
#include <csignal>
#include <cstdlib>

static volatile sig_atomic_t interrupted=0;
static void stopReceiver(int){interrupted=1;}
static AudioDeviceID resized=0;
static UInt32 previous=0,requested=0;
static AudioObjectPropertyAddress sizeAddress{kAudioDevicePropertyBufferFrameSize,kAudioObjectPropertyScopeGlobal,kAudioObjectPropertyElementMain};
static void restore(){
    UInt32 current=0,bytes=sizeof current;
    if(resized && AudioObjectGetPropertyData(resized,&sizeAddress,0,nullptr,&bytes,&current)==noErr && current==requested){
        if(AudioObjectSetPropertyData(resized,&sizeAddress,0,nullptr,sizeof previous,&previous)!=noErr)
            fprintf(stderr,"Could not restore original buffer %u\n",previous);
    }
}
static Queue q;
static std::atomic<int> leadUs{-1}, burst{0};
static std::atomic<bool> live{false};
static unsigned target=576;
static float master=0;
static OSStatus render(void*, AudioUnitRenderActionFlags*, const AudioTimeStamp* stamp,
                       UInt32, UInt32 n, AudioBufferList* buffers){
    auto &b=buffers->mBuffers[0];
    if(buffers->mNumberBuffers!=1 || b.mDataByteSize<n*8)return kAudio_ParamError;
    float* dst=static_cast<float*>(b.mData);
    burst=n;
    auto now=AudioGetCurrentHostTime();
    if((stamp->mFlags & kAudioTimeStampHostTimeValid) && stamp->mHostTime>=now)
        leadUs=int(AudioConvertHostTimeToNanos(stamp->mHostTime-now)/1000);
    else leadUs=-1;
    float mono[4096]{};
    if(n>4096){memset(dst,0,n*8);return noErr;}
    q.mix(mono,n,target);
    const float goal=live.load()?0.1f:0.f;
    for(unsigned i=0;i<n;i++){
        master+=std::clamp(goal-master,-0.004f,0.004f);
        auto v=mono[i]*master;
        dst[2*i]=dst[2*i+1]=v/(1.f+std::abs(v));
    }
    return noErr;
}
static void check(OSStatus code){
    if(code){fprintf(stderr,"Core Audio error %d\n",int(code));exit(1);}
}
static AudioUnit startOutput(AudioDeviceID device){
    AudioComponentDescription d{kAudioUnitType_Output,kAudioUnitSubType_HALOutput,kAudioUnitManufacturer_Apple,0,0};
    AudioUnit u=nullptr;
    check(AudioComponentInstanceNew(AudioComponentFindNext(nullptr,&d),&u));
    check(AudioUnitSetProperty(u,kAudioOutputUnitProperty_CurrentDevice,kAudioUnitScope_Global,0,&device,sizeof device));
    AudioStreamBasicDescription f{48000,kAudioFormatLinearPCM,kAudioFormatFlagsNativeFloatPacked,8,1,8,2,32,0};
    check(AudioUnitSetProperty(u,kAudioUnitProperty_StreamFormat,kAudioUnitScope_Input,0,&f,sizeof f));
    AURenderCallbackStruct callback{render,nullptr};
    check(AudioUnitSetProperty(u,kAudioUnitProperty_SetRenderCallback,kAudioUnitScope_Input,0,&callback,sizeof callback));
    check(AudioUnitInitialize(u));
    check(AudioOutputUnitStart(u));
    return u;
}
template<class T> T property(AudioObjectID object, AudioObjectPropertySelector selector){
    AudioObjectPropertyAddress address{selector,kAudioObjectPropertyScopeGlobal,kAudioObjectPropertyElementMain};
    T value{};
    UInt32 bytes=sizeof value;
    check(AudioObjectGetPropertyData(object,&address,0,nullptr,&bytes,&value));
    return value;
}
static uint32_t word(const unsigned char* p){
    uint32_t v;memcpy(&v,p,4);return ntohl(v);
}
static bool lan(uint32_t a){
    return (a>>24)==10 || (a>>16)==0xc0a8 || (a>>20)==0xac1;
}
int main(int argc,char** argv){
    if(argc<2 || argc>4){
        fprintf(stderr,"Usage: roommic-mac PRIVATE_MAC_IP [target_ms] [seconds]\n");return 1;
    }
    int ms=argc>2?atoi(argv[2]):12;
    int seconds=argc>3?atoi(argv[3]):300;
    if(ms<1||ms>80||seconds<1||seconds>7200)return 1;
    target=ms*48;
    sockaddr_in local{};
    local.sin_family=AF_INET;local.sin_port=htons(41748);
    if(inet_pton(AF_INET,argv[1],&local.sin_addr)!=1 || !lan(ntohl(local.sin_addr.s_addr)))return 1;
    int fd=socket(AF_INET,SOCK_DGRAM,0);
    if(bind(fd,(sockaddr*)&local,sizeof local)<0){perror("bind");return 1;}
    auto device=property<AudioDeviceID>(kAudioObjectSystemObject,kAudioHardwarePropertyDefaultOutputDevice);
    auto kind=property<UInt32>(device,kAudioDevicePropertyTransportType);
    auto rate=property<Float64>(device,kAudioDevicePropertyNominalSampleRate);
    if((kind!=kAudioDeviceTransportTypeBuiltIn && kind!=kAudioDeviceTransportTypeUSB) || rate!=48000){
        fprintf(stderr,"Select a built-in or USB 48 kHz output before starting.\n");return 1;
    }
    // Optional device-wide buffer experiment. Do not touch sample rate or volume.
    signal(SIGINT,stopReceiver);
    signal(SIGTERM,stopReceiver);
    signal(SIGHUP,stopReceiver);
    if(const char* frames=getenv("ROOMMIC_FRAMES")){
        requested=atoi(frames);
        if(requested!=128 && requested!=256)return 1;
        previous=property<UInt32>(device,kAudioDevicePropertyBufferFrameSize);
        if(requested!=previous){
            std::atexit(restore);
            check(AudioObjectSetPropertyData(device,&sizeAddress,0,nullptr,sizeof requested,&requested));
            resized=device;
            usleep(100000);
        }
    }
    auto u=startOutput(device);
    auto cipher=EVP_CIPHER_CTX_new();
    unsigned char key[16];
    if(!cipher || RAND_bytes(key,sizeof key)!=1)return 1;
    bool interactive=isatty(STDIN_FILENO)&&isatty(STDOUT_FILENO);
    printf("RoomMic %s · 48 kHz · target %d ms · muted\n",argv[1],ms);
    if(interactive){
        printf("Key ");for(auto v:key)printf("%02x",v);
        printf("\nEnter u to unmute, m to mute, q to stop. Press Return after each command.\n");
    }else{
        // Only for automated synthetic tests. Key is sent over a private pipe.
        if(getenv("ROOMMIC_PIPE_KEY")){for(auto v:key)printf("%02x",v);puts("");}
    }
    fflush(stdout);
    uint64_t id=0;
    uint32_t expected=0, packets=0, missing=0,late=0;
    sockaddr_in origin{};
    auto start=AudioGetCurrentHostTime();
    double report=0;
    unsigned char bytes[1024];
    while(true){
        double elapsed=AudioConvertHostTimeToNanos(AudioGetCurrentHostTime()-start)/1e9;
        if(interrupted || elapsed>=seconds)break;
        if(elapsed>=report){
            printf("%.2f live=%d burst=%d lead_us=%d packets=%u missing=%u late=%u queue_ms=%.2f empty=%u skipped=%u peak=%d\n",
                   elapsed,int(live.load()),burst.load(),leadUs.load(),packets,missing,late,q.depth()/48.,q.starve.load(),q.skipped.load(),q.peak.exchange(0));
            fflush(stdout);
            report+=0.25;
            if(property<AudioDeviceID>(kAudioObjectSystemObject,kAudioHardwarePropertyDefaultOutputDevice)!=device)break;
        }
        pollfd events[]={{fd,POLLIN,0},{interactive?0:-1,POLLIN,0}};
        if(poll(events,2,30)<1)continue;
        if(events[1].revents){
            char cmd[64];
            if(!fgets(cmd,sizeof cmd,stdin)||cmd[0]=='q')break;
            live=(cmd[0]=='u' && packets>0);
        }
        if(!events[0].revents)continue;
        sockaddr_in from{};socklen_t size=sizeof from;
        int len=recvfrom(fd,bytes,sizeof bytes,0,(sockaddr*)&from,&size);
        if(len<36||len%2||!lan(ntohl(from.sin_addr.s_addr)))continue;
        int n=(len-36)/2;
        if(n!=48&&n!=96&&n!=120&&n!=240&&n!=480)continue;
        uint64_t stream;memcpy(&stream,bytes,8);
        auto seq=word(bytes+8);
        if(seq>=0x80000000 || ((uint64_t(word(bytes+12))<<32)|word(bytes+16))!=uint64_t(seq)*n)continue;
        if(packets && (id!=stream || origin.sin_addr.s_addr!=from.sin_addr.s_addr || origin.sin_port!=from.sin_port))continue;
        int16_t pcm[496];int written=0,end=0;
        auto p=reinterpret_cast<unsigned char*>(pcm);
        if(EVP_DecryptInit_ex(cipher,EVP_aes_128_gcm(),nullptr,key,bytes)!=1 ||
           EVP_DecryptUpdate(cipher,nullptr,&written,bytes,20)!=1 ||
           EVP_DecryptUpdate(cipher,p,&written,bytes+20,2*n)!=1 ||
           EVP_CIPHER_CTX_ctrl(cipher,EVP_CTRL_GCM_SET_TAG,16,bytes+len-16)!=1 ||
           EVP_DecryptFinal_ex(cipher,p+written,&end)!=1 || written+end!=2*n)continue;
        if(!packets){id=stream;origin=from;expected=seq;}
        if(seq<expected){late++;continue;}
        missing+=seq-expected;expected=seq+1;packets++;
        q.push(pcm,n,1);
        if(seq%100==0)sendto(fd,bytes+len-16,16,0,(sockaddr*)&from,size);
    }
    live=false;
    AudioOutputUnitStop(u);
    AudioUnitUninitialize(u);
    AudioComponentInstanceDispose(u);
    EVP_CIPHER_CTX_free(cipher);
    close(fd);
}
