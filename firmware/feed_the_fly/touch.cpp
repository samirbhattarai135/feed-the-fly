#include "touch.h"

#include <Arduino.h>

#include "config.h"
#include "tap.h"

static TapDetector sugar_tap;
static TapDetector bitter_tap;
static bool boot_was_down = false;

static void calibrate(TapDetector &tap, int pin) {
    for (int i = 0; i < kTouchWarmupReads; ++i) touchRead(pin);  // first reads after init can be 0
    uint32_t sum = 0;
    uint16_t low = UINT16_MAX, high = 0;
    for (int i = 0; i < kTouchCalibrationSamples; ++i) {
        const uint16_t value = touchRead(pin);
        sum += value;
        if (value < low) low = value;
        if (value > high) high = value;
    }
    const uint32_t baseline = sum / kTouchCalibrationSamples;
    const uint32_t noise = max<uint32_t>(baseline - low, high - baseline);
    tap.calibrate(baseline, noise, kTouchNoiseFactor, kTouchFractionDivisor);
}

void touch_begin() {
    pinMode(kPinBootButton, INPUT_PULLUP);
    calibrate(sugar_tap, kPinSugarTouch);
    calibrate(bitter_tap, kPinBitterTouch);
}

Levels touch_poll(Levels current) {
    if (sugar_tap.update(touchRead(kPinSugarTouch))) current.sugar = next_level(current.sugar, FLY_N_LEVELS);
    if (bitter_tap.update(touchRead(kPinBitterTouch))) current.bitter = next_level(current.bitter, FLY_N_LEVELS);

    const bool boot_down = digitalRead(kPinBootButton) == LOW;
    if (boot_down && !boot_was_down) current = Levels{};
    boot_was_down = boot_down;
    return current;
}
