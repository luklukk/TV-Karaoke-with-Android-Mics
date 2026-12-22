#pragma once
#include <algorithm>
#include <cmath>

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
