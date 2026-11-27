#include "snapshot.h"

#include <Arduino.h>

static portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
static Snapshot shared;
static Levels wanted;

void snapshot_init() {
    shared = Snapshot{};
    wanted = Levels{};
}

Levels snapshot_brain_exchange(uint32_t step, float mn9_rate_hz, uint64_t new_raster_bits,
                               uint16_t duty_permille, uint32_t dropped_ms, Levels applied) {
    portENTER_CRITICAL(&lock);
    shared.step = step;
    shared.mn9_rate_hz = mn9_rate_hz;
    shared.raster_bits |= new_raster_bits;
    shared.duty_permille = duty_permille;
    shared.dropped_ms = dropped_ms;
    shared.applied = applied;
    const Levels levels = wanted;
    portEXIT_CRITICAL(&lock);
    return levels;
}

Snapshot snapshot_ui_take() {
    portENTER_CRITICAL(&lock);
    const Snapshot copy = shared;
    shared.raster_bits = 0;
    portEXIT_CRITICAL(&lock);
    return copy;
}

void snapshot_ui_set_levels(Levels levels) {
    portENTER_CRITICAL(&lock);
    wanted = levels;
    portEXIT_CRITICAL(&lock);
}

Levels snapshot_ui_get_levels() {
    portENTER_CRITICAL(&lock);
    const Levels levels = wanted;
    portEXIT_CRITICAL(&lock);
    return levels;
}

uint16_t snapshot_duty_permille() {
    portENTER_CRITICAL(&lock);
    const uint16_t duty = shared.duty_permille;
    portEXIT_CRITICAL(&lock);
    return duty;
}

uint32_t snapshot_dropped_ms() {
    portENTER_CRITICAL(&lock);
    const uint32_t dropped = shared.dropped_ms;
    portEXIT_CRITICAL(&lock);
    return dropped;
}
