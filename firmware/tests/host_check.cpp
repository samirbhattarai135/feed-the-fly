// Host check for the Arduino-free logic. Run: c++ -std=c++17 -Wall -Wextra -o /tmp/hc host_check.cpp && /tmp/hc
#include <cassert>
#include <cmath>
#include <cstdio>

#include "../feed_the_fly/rate_filter.h"
#include "../feed_the_fly/press.h"

int main() {
    // Level cycling wraps and stays in range.
    uint8_t level = 0;
    for (int i = 0; i < 5; ++i) level = next_level(level, 5);
    assert(level == 0);
    assert(next_level(3, 5) == 4);

    // Constant 100 spikes/s (one spike every 10 ms) converges to 100 Hz; step response
    // reaches 1 - 1/e of the target after one tau.
    RateFilter filter;
    float at_tau = 0;
    for (int ms = 1; ms <= 1000; ++ms) {
        filter.update(ms % 10 == 0 ? 1 : 0, 1.0f, 100.0f);
        if (ms == 100) at_tau = filter.rate_hz;
    }
    assert(std::fabs(filter.rate_hz - 100.0f) < 5.0f);
    assert(at_tau > 55.0f && at_tau < 70.0f);
    for (int ms = 0; ms < 2000; ++ms) filter.update(0, 1.0f, 100.0f);
    assert(filter.rate_hz < 0.01f);

    // Press detector: reports once, only after the pin stays LOW for stable_ms.
    PressDetector press;
    assert(!press.update(true, 1000, 20));    // first LOW sample, bounce not yet ruled out
    assert(!press.update(false, 1005, 20));   // bounced back high: forgotten
    assert(!press.update(true, 1010, 20));    // new LOW
    assert(!press.update(true, 1029, 20));    // 19 ms: not yet
    assert(press.update(true, 1030, 20));     // 20 ms: one press
    assert(!press.update(true, 1500, 20));    // held: no repeat
    assert(!press.update(false, 1600, 20));   // released
    assert(!press.update(true, 2000, 20));
    assert(press.update(true, 2040, 20));     // second press
    std::puts("host_check ok");
    return 0;
}
