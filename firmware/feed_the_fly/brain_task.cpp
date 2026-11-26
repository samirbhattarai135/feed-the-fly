#include "brain_task.h"

#include <Arduino.h>
#include <atomic>
#include <esp_timer.h>

#include "buzzer.h"
#include "config.h"
#include "rate_filter.h"
#include "snapshot.h"

enum class Park : int { kRunning, kRequested, kParked };

static fly_engine engine;
static uint8_t raster_row_of[FLY_N_NEURONS];  // neuron index -> raster row, or kNoRow
constexpr uint8_t kNoRow = 0xFF;
static std::atomic<int> park_state{static_cast<int>(Park::kRunning)};

static void build_row_map() {
    for (uint8_t &row : raster_row_of) row = kNoRow;
    for (int row = 0; row < FLY_RASTER_ROWS; ++row) raster_row_of[fly_raster_row[row]] = static_cast<uint8_t>(row);
}

// Runs one millisecond of fly time. Returns the MN9 spike count; ORs raster rows into *bits.
static uint32_t run_one_ms(uint64_t *bits) {
    uint32_t mn9_spikes = 0;
    for (int i = 0; i < kStepsPerMs; ++i) {
        const uint16_t *spiked;
        const uint16_t count = fly_engine_step(&engine, &spiked);
        for (uint16_t k = 0; k < count; ++k) {
            const uint16_t neuron = spiked[k];
            if (neuron == FLY_MN9) ++mn9_spikes;
            if (raster_row_of[neuron] != kNoRow) *bits |= 1ull << raster_row_of[neuron];
        }
    }
    return mn9_spikes;
}

static void brain_main(void *) {
    RateFilter filter;
    Levels applied{};
    fly_engine_init(&engine, kBrainSeed);

    int64_t anchor_us = esp_timer_get_time();  // wall time of fly time zero
    uint32_t done_ms = 0;
    uint32_t dropped_ms = 0;
    int64_t busy_us = 0;
    int64_t window_start_us = anchor_us;
    uint16_t duty_permille = 0;

    for (;;) {
        if (park_state.load() != static_cast<int>(Park::kRunning)) {
            buzzer_set(false);
            park_state.store(static_cast<int>(Park::kParked));
            while (park_state.load() == static_cast<int>(Park::kParked)) vTaskDelay(1);
            // Reclaimed: the borrower left the engine in an arbitrary state.
            fly_engine_init(&engine, kBrainSeed);
            filter.reset();
            anchor_us = window_start_us = esp_timer_get_time();
            done_ms = 0;
            busy_us = 0;
            continue;
        }

        const int64_t now_us = esp_timer_get_time();
        const uint32_t due_ms = static_cast<uint32_t>((now_us - anchor_us) / 1000);
        if (due_ms <= done_ms) {
            vTaskDelay(1);  // nothing due; the only yield, never inside a batch
            continue;
        }
        if (due_ms - done_ms > kMaxLagMs) {
            // Too slow to catch up: skip the backlog, keep the next batch current.
            const uint32_t skip = due_ms - done_ms - 1;
            done_ms += skip;
            dropped_ms += skip;
            vTaskDelay(1);  // overloaded: still give the loop task (serial commands) a turn
        }

        const int64_t batch_start_us = esp_timer_get_time();
        fly_engine_set_input_hz(&engine, fly_level_hz[applied.sugar], fly_level_hz[applied.bitter]);
        uint64_t bits = 0;
        const uint32_t mn9_spikes = run_one_ms(&bits);
        ++done_ms;
        filter.update(mn9_spikes, 1.0f, kRateTauMs);
        buzzer_set(mn9_spikes > 0);
        busy_us += esp_timer_get_time() - batch_start_us;

        const int64_t end_us = esp_timer_get_time();
        if (end_us - window_start_us >= kDutyWindowUs) {
            duty_permille = static_cast<uint16_t>(busy_us * 1000 / (end_us - window_start_us));
            busy_us = 0;
            window_start_us = end_us;
        }
        applied = snapshot_brain_exchange(engine.step, filter.rate_hz, bits, duty_permille, dropped_ms, applied);
    }
}

void brain_start() {
    build_row_map();
    xTaskCreatePinnedToCore(brain_main, "brain", kBrainStackBytes, nullptr, kBrainPriority, nullptr, kBrainCore);
}

fly_engine *brain_lend_engine() {
    park_state.store(static_cast<int>(Park::kRequested));
    while (park_state.load() != static_cast<int>(Park::kParked)) vTaskDelay(1);
    return &engine;
}

void brain_reclaim_engine() { park_state.store(static_cast<int>(Park::kRunning)); }
