// Host check for the Arduino-free logic. Run: c++ -std=c++17 -Wall -Wextra -o /tmp/hc host_check.cpp && /tmp/hc
#include <cassert>
#include <cmath>
#include <cstdio>

#include "../feed_the_fly/rate_filter.h"
#include "../feed_the_fly/tap.h"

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

    // Tap detector: one tap per touch, hysteresis, noise does not trigger.
    TapDetector tap;
    tap.calibrate(60, 2, 4, 10);  // margin = max(8, 6) = 8: press below 52, release above 56
    assert(tap.press_below == 52 && tap.release_above == 56);
    assert(!tap.update(59) && !tap.update(54));
    assert(tap.update(20));
    assert(!tap.update(20) && !tap.update(55));  // still pressed, inside hysteresis band
    assert(!tap.update(58));                     // released
    assert(tap.update(10));                      // second tap
    std::puts("host_check ok");
    return 0;
}
