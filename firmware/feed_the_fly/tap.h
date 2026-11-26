// Touch tap detection and taste-level cycling. Plain C++, no Arduino dependency.
// ESP32 touchRead() falls when a finger touches the pad.
#ifndef FTF_TAP_H
#define FTF_TAP_H

#include <stdint.h>

inline uint8_t next_level(uint8_t level, uint8_t level_count) {
    return static_cast<uint8_t>((level + 1u) % level_count);
}

// Hysteresis detector. A tap is the transition from released to pressed.
struct TapDetector {
    uint16_t press_below = 0;    // value under this: pressed
    uint16_t release_above = 0;  // value over this: released
    bool is_pressed = false;

    // Baseline is the mean of untouched samples, noise the largest deviation seen in them.
    // The press margin is the larger of `noise_factor` x noise and baseline / `fraction_divisor`.
    void calibrate(uint32_t baseline, uint32_t noise, uint32_t noise_factor, uint32_t fraction_divisor) {
        uint32_t margin = noise * noise_factor;
        const uint32_t fraction = baseline / fraction_divisor;
        if (margin < fraction) margin = fraction;
        if (margin < 2) margin = 2;
        if (margin >= baseline) margin = baseline - 1;
        press_below = static_cast<uint16_t>(baseline - margin);
        release_above = static_cast<uint16_t>(baseline - margin / 2);
        is_pressed = false;
    }

    // Returns true on the sample that starts a new touch.
    bool update(uint16_t value) {
        if (!is_pressed && value < press_below) {
            is_pressed = true;
            return true;
        }
        if (is_pressed && value > release_above) is_pressed = false;
        return false;
    }
};

#endif
