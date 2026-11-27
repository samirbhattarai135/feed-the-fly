#include "brain_task.h"

#include <Arduino.h>
#include <atomic>
#include <esp_cpu.h>
#include <esp_heap_caps.h>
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
static void *ram_tables;  // RAM copy of the connection tables (about 100 KB), or null if the heap was too small

// Two-core stepping. Part 0 runs on the brain task, part 1 on the helper task, which sleeps between batches.
static TaskHandle_t helper_task;
static std::atomic<uint32_t> arrived[FLY_N_PARTS];  // steps of the current batch each part has finished
static std::atomic<bool> helper_done{true};
static fly_engine *batch_engine;
static uint32_t batch_first, batch_count;
static BrainCoreStats stats;
static std::atomic<int> forced_sugar{-1}, forced_bitter{-1};

static void build_row_map() {
    for (uint8_t &row : raster_row_of) row = kNoRow;
    for (int row = 0; row < FLY_RASTER_ROWS; ++row) raster_row_of[fly_raster_row[row]] = static_cast<uint8_t>(row);
}

void brain_use_ram_tables(fly_engine *e) {
    if (ram_tables) fly_engine_use_ram_tables(e, ram_tables);
}

// One part's share of a batch. Part p may begin step s only once the other part has finished step
// s - FLY_SKEW_STEPS (see fly_engine.h); that wait is the only synchronisation, and it rarely blocks.
static void run_part(unsigned part, fly_engine *e, uint32_t first, uint32_t count) {
    const unsigned other = 1 - part;
    uint32_t work = 0, wait = 0;
    for (uint32_t s = 0; s < count; ++s) {
        const uint32_t t0 = esp_cpu_get_cycle_count();
        while (arrived[other].load() + FLY_SKEW_STEPS <= s) {
            for (int pause = 0; pause < 16; ++pause) __asm__ volatile("nop; nop; nop; nop");
        }
        const uint32_t t1 = esp_cpu_get_cycle_count();
        fly_engine_part_step(e, part, first + s);
        arrived[part].store(s + 1);
        work += esp_cpu_get_cycle_count() - t1;
        wait += t1 - t0;
    }
    stats.work_cycles[part] += work;
    stats.wait_cycles[part] += wait;
}

static void helper_main(void *) {
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        run_part(1, batch_engine, batch_first, batch_count);
        helper_done.store(true);
    }
}

void brain_run_steps(fly_engine *e, uint32_t count) {
    if (count == 0) return;
    batch_engine = e;
    batch_first = e->step;
    batch_count = count;
    arrived[0].store(0);
    arrived[1].store(0);
    helper_done.store(false);
    xTaskNotifyGive(helper_task);
    run_part(0, e, batch_first, count);
    while (!helper_done.load()) {
    }
}

void brain_stats_reset() { stats = BrainCoreStats{}; }
BrainCoreStats brain_stats() { return stats; }
void brain_force_levels(int sugar, int bitter) {
    forced_sugar.store(sugar);
    forced_bitter.store(bitter);
}

// Runs one millisecond of fly time. Returns the MN9 spike count; ORs raster rows into *bits.
static uint32_t run_one_ms(uint64_t *bits) {
    uint32_t mn9_spikes = 0;
    const uint32_t first = engine.step;
    static uint16_t spiked[FLY_N_NEURONS];
    brain_run_steps(&engine, kStepsPerMs);
    for (int i = 0; i < kStepsPerMs; ++i) {
        const uint16_t count = fly_engine_spikes(&engine, first + i, spiked);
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
    brain_use_ram_tables(&engine);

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
            brain_use_ram_tables(&engine);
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
        const int forced_s = forced_sugar.load(), forced_b = forced_bitter.load();
        fly_engine_set_input_hz(&engine, fly_level_hz[forced_s >= 0 ? forced_s : applied.sugar],
                                fly_level_hz[forced_b >= 0 ? forced_b : applied.bitter]);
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
    ram_tables = heap_caps_malloc(fly_engine_ram_tables_bytes(), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    if (!ram_tables) Serial.println("WARN no heap for RAM tables; reading them from flash");
    xTaskCreatePinnedToCore(helper_main, "brain2", kHelperStackBytes, nullptr, kHelperPriority, &helper_task, kHelperCore);
    xTaskCreatePinnedToCore(brain_main, "brain", kBrainStackBytes, nullptr, kBrainPriority, nullptr, kBrainCore);
}

fly_engine *brain_lend_engine() {
    park_state.store(static_cast<int>(Park::kRequested));
    while (park_state.load() != static_cast<int>(Park::kParked)) vTaskDelay(1);
    return &engine;
}

void brain_reclaim_engine() { park_state.store(static_cast<int>(Park::kRunning)); }
