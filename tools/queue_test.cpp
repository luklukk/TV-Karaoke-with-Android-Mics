#include "../app/src/main/cpp/queue.h"
#include <cassert>
#include <cstdio>
int main(){
    Queue q;
    int16_t input[480], out[480];
    std::fill_n(input,480,8192);
    for(unsigned n:{48,96,120,240,480}){
        for(int i=0;i<5000;i++){
            q.push(input,n,1);
            assert(q.pop(out,n)==int(n));
            assert(out[n-1]==8191);
        }
    }
    assert(q.depth()==0);
    float mix[192]{};
    q.push(input,192,1);
    q.mix(mix,192,384);
    assert(mix[0]==0);
    q.push(input,192,1);
    q.mix(mix,192,384);
    assert(mix[191]>0 && q.depth()==192);
    for(int i=0;i<50000;i++){
        q.push(input,192+(i%50==0),1);
        std::fill_n(mix,192,0);
        q.mix(mix,192,384);
    }
    assert(!q.overflow && !q.starve && !q.skipped);
    assert(q.depth()<480);
    for(int i=0;i<40;i++)q.push(input,480,1);
    assert(q.overflow>0);
    q.mix(mix,192,384);
    assert(q.skipped>0 && q.depth()<384);
    puts("queue tests passed");
}
