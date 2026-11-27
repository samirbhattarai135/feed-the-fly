// Button press detection and taste-level cycling. Plain C++, no Arduino dependency.
#ifndef FTF_PRESS_H
#define FTF_PRESS_H

#include <stdint.h>

inline uint8_t next_level(uint8_t level, uint8_t level_count) {
    return static_cast<uint8_t>((level + 1u) % level_count);
}

// Debounces an active-low button sampled at irregular times. A press is reported once, on the
// sample that finds the pin still LOW at least `stable_ms` after it first went LOW.
struct PressDetector {
    bool is_down = false;       // pin has been LOW since `low_since_ms`
    bool is_reported = false;   // this press has already been returned
    uint32_t low_since_ms = 0;

    bool update(bool pin_is_low, uint32_t now_ms, uint32_t stable_ms) {
        if (!pin_is_low) {
            is_down = is_reported = false;
            return false;
        }
        if (!is_down) {
            is_down = true;
            low_since_ms = now_ms;
        }
        if (!is_reported && now_ms - low_since_ms >= stable_ms) {
            is_reported = true;
            return true;
        }
        return false;
    }
};

#endif
