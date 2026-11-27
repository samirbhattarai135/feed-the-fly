#include "buttons.h"

#include <Arduino.h>

#include "config.h"
#include "press.h"

static PressDetector sugar_press;
static PressDetector bitter_press;
static PressDetector boot_press;

void buttons_begin() {
    pinMode(kPinSugarButton, INPUT_PULLUP);
    pinMode(kPinBitterButton, INPUT_PULLUP);
    pinMode(kPinBootButton, INPUT_PULLUP);
}

Levels buttons_poll(Levels current) {
    const uint32_t now_ms = millis();
    if (sugar_press.update(digitalRead(kPinSugarButton) == LOW, now_ms, kDebounceMs))
        current.sugar = next_level(current.sugar, FLY_N_LEVELS);
    if (bitter_press.update(digitalRead(kPinBitterButton) == LOW, now_ms, kDebounceMs))
        current.bitter = next_level(current.bitter, FLY_N_LEVELS);
    if (boot_press.update(digitalRead(kPinBootButton) == LOW, now_ms, kDebounceMs)) current = Levels{};
    return current;
}
