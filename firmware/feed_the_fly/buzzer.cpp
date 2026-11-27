#include "buzzer.h"

#include <Arduino.h>

#include "config.h"

void buzzer_begin() {
    pinMode(kPinBuzzer, OUTPUT);
    digitalWrite(kPinBuzzer, LOW);
}

void buzzer_set(bool on) { digitalWrite(kPinBuzzer, on ? HIGH : LOW); }
