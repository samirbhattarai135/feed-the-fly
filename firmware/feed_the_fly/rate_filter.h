// Exponential smoothing of a spike count into a rate. Plain C++, no Arduino dependency.
#ifndef FTF_RATE_FILTER_H
#define FTF_RATE_FILTER_H

#include <stdint.h>

struct RateFilter {
    float rate_hz = 0.0f;

    // Call once per `dt_ms` of fly time with the spikes seen in that interval.
    void update(uint32_t spikes, float dt_ms, float tau_ms) {
        const float instantaneous_hz = static_cast<float>(spikes) * 1000.0f / dt_ms;
        rate_hz += (instantaneous_hz - rate_hz) * (dt_ms / tau_ms);
    }
    void reset() { rate_hz = 0.0f; }
};

#endif
