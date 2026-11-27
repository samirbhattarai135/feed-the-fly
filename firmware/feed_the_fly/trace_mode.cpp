#include "trace_mode.h"

#include <Arduino.h>
#include <esp_timer.h>
#include <stdio.h>
#include <string.h>

#include "brain_task.h"
#include "config.h"
#include "snapshot.h"

namespace {

struct ScriptEvent {
    uint32_t t;
    uint16_t sugar_hz;
    uint16_t bitter_hz;
};

ScriptEvent events[kMaxScriptEvents];

// Buffers trace output so each Serial.write carries many lines.
class Out {
public:
    void text(const char *s) {
        while (*s) put(*s++);
    }
    void number(uint32_t value) {
        char digits[10];
        int n = 0;
        do digits[n++] = static_cast<char>('0' + value % 10), value /= 10;
        while (value);
        while (n) put(digits[--n]);
    }
    void hex8(uint32_t value) {
        for (int shift = 28; shift >= 0; shift -= 4) put("0123456789abcdef"[(value >> shift) & 0xF]);
    }
    void put(char c) {
        if (used_ == sizeof buffer_) flush();
        buffer_[used_++] = c;
    }
    void flush() {
        Serial.write(reinterpret_cast<const uint8_t *>(buffer_), used_);
        used_ = 0;
    }

private:
    char buffer_[256];
    size_t used_ = 0;
};

void send_banner() {
    Serial.printf("FTF 1 %s %s N=%d\n", FLY_CONNECTOME_VERSION, FLY_CONNECTOME_SHA256, FLY_N_NEURONS);
}

bool read_line(char *line, size_t capacity, uint32_t timeout_ms) {
    size_t length = 0;
    const uint32_t start = millis();
    while (millis() - start < timeout_ms) {
        if (!Serial.available()) {
            vTaskDelay(1);
            continue;
        }
        const char c = static_cast<char>(Serial.read());
        if (c == '\r') continue;
        if (c == '\n') {
            line[length] = '\0';
            return true;
        }
        if (length + 1 < capacity) line[length++] = c;
    }
    return false;
}

void run_trace(uint32_t seed, uint32_t steps, int event_count) {
    char line[64];
    for (int i = 0; i < event_count; ++i) {
        unsigned t, sugar, bitter;
        if (!read_line(line, sizeof line, 2000) || sscanf(line, "E %u %u %u", &t, &sugar, &bitter) != 3 ||
            sugar > 1000 || bitter > 1000 || (i > 0 && t < events[i - 1].t)) {
            Serial.println("ERR bad event line");
            return;
        }
        events[i] = {t, static_cast<uint16_t>(sugar), static_cast<uint16_t>(bitter)};
    }

    fly_engine *engine = brain_lend_engine();
    fly_engine_init(engine, seed);
    fly_engine_set_input_hz(engine, 0, 0);
    Out out;
    int next_event = 0;
    static uint16_t spiked[FLY_N_NEURONS];
    // Steps run in chunks across both cores. A chunk ends before the next event, at each state hash and at the
    // end, so rates change and hashes are taken only while both cores are idle.
    for (uint32_t t = 0; t < steps;) {
        while (next_event < event_count && events[next_event].t == t) {
            fly_engine_set_input_hz(engine, events[next_event].sugar_hz, events[next_event].bitter_hz);
            ++next_event;
        }
        uint32_t chunk = kStepsPerMs;
        if (steps - t < chunk) chunk = steps - t;
        if (1000 - t % 1000 < chunk) chunk = 1000 - t % 1000;
        if (next_event < event_count && events[next_event].t - t < chunk) chunk = events[next_event].t - t;
        brain_run_steps(engine, chunk);
        for (uint32_t i = 0; i < chunk; ++i) {
            const uint16_t count = fly_engine_spikes(engine, t + i, spiked);
            if (count) {
                out.text("S ");
                out.number(t + i);
                for (uint16_t k = 0; k < count; ++k) {
                    out.put(' ');
                    out.number(spiked[k]);
                }
                out.put('\n');
            }
        }
        t += chunk;
        if (t % 1000 == 0 || t == steps) {
            out.text("H ");
            out.number(t - 1);
            out.put(' ');
            out.hex8(fly_engine_state_crc32(engine));
            out.put('\n');
        }
    }
    out.text("DONE\n");
    out.flush();
    brain_reclaim_engine();
}

// Runs the engine flat out for kBenchmarkMs on both cores and reports steps per second and per-core load.
void bench_one(fly_engine *engine, const char *label, uint16_t sugar_hz, uint16_t bitter_hz) {
    fly_engine_init(engine, kBrainSeed);
    brain_use_ram_tables(engine);
    fly_engine_set_input_hz(engine, sugar_hz, bitter_hz);
    brain_stats_reset();
    const int64_t start_us = esp_timer_get_time();
    uint32_t steps = 0;
    int64_t elapsed_us;
    do {
        for (int i = 0; i < 10; ++i) brain_run_steps(engine, kStepsPerMs);
        steps += 10 * kStepsPerMs;
        elapsed_us = esp_timer_get_time() - start_us;
    } while (elapsed_us < static_cast<int64_t>(kBenchmarkMs) * 1000);
    const uint32_t steps_per_s = static_cast<uint32_t>(steps * 1000000LL / elapsed_us);
    const BrainCoreStats stats = brain_stats();
    const uint64_t cycles = static_cast<uint64_t>(elapsed_us) * 240;  // 240 MHz
    // 10000 steps/s is real time; duty is the fraction of the wall time real time would need.
    Serial.printf("BENCH %s steps_per_s=%u realtime_duty_pct=%u core0_work_pct=%u core0_wait_pct=%u "
                  "core1_work_pct=%u core1_wait_pct=%u\n",
                  label, static_cast<unsigned>(steps_per_s),
                  static_cast<unsigned>(10000ULL * 100 / (steps_per_s ? steps_per_s : 1)),
                  static_cast<unsigned>(stats.work_cycles[1] * 100ULL / cycles),
                  static_cast<unsigned>(stats.wait_cycles[1] * 100ULL / cycles),
                  static_cast<unsigned>(stats.work_cycles[0] * 100ULL / cycles),
                  static_cast<unsigned>(stats.wait_cycles[0] * 100ULL / cycles));
}

void run_benchmark() {
    Serial.printf("BENCH live_brain_duty_permille=%u\n", static_cast<unsigned>(snapshot_duty_permille()));
    fly_engine *engine = brain_lend_engine();
    bench_one(engine, "silent", 0, 0);
    bench_one(engine, "sugar_max", fly_level_hz[FLY_N_LEVELS - 1], 0);
    bench_one(engine, "bitter_max", 0, fly_level_hz[FLY_N_LEVELS - 1]);
    bench_one(engine, "both_max", fly_level_hz[FLY_N_LEVELS - 1], fly_level_hz[FLY_N_LEVELS - 1]);
    brain_reclaim_engine();
    Serial.println("DONE");
}

// LIVE <sugar_level> <bitter_level> <seconds>: forces the taste levels on the live brain, then reports its
// real-time duty and dropped fly milliseconds every 5 s.
void run_live(int sugar, int bitter, unsigned seconds) {
    brain_force_levels(sugar, bitter);
    for (unsigned s = 5; s <= seconds + 4; s += 5) {
        vTaskDelay(pdMS_TO_TICKS(5000));
        Serial.printf("LIVE t=%us duty_permille=%u dropped_ms=%u\n", s, static_cast<unsigned>(snapshot_duty_permille()),
                      static_cast<unsigned>(snapshot_dropped_ms()));
    }
    brain_force_levels(-1, -1);
    Serial.println("DONE");
}

void run_command(const char *line) {
    unsigned seed, steps, event_count, live_seconds;
    int live_sugar, live_bitter;
    if (strcmp(line, "PING") == 0) {
        send_banner();
    } else if (sscanf(line, "LIVE %d %d %u", &live_sugar, &live_bitter, &live_seconds) == 3) {
        run_live(live_sugar, live_bitter, live_seconds);
    } else if (strcmp(line, "BENCH") == 0) {
        run_benchmark();
    } else if (sscanf(line, "RUN %u %u %u", &seed, &steps, &event_count) == 3) {
        if (event_count > kMaxScriptEvents) {
            Serial.println("ERR too many events");
            return;
        }
        run_trace(seed, steps, static_cast<int>(event_count));
    } else if (line[0] != '\0') {
        Serial.println("ERR unknown command");
    }
}

}  // namespace

void trace_mode_poll() {
    static char line[64];
    static size_t length = 0;
    while (Serial.available()) {
        const char c = static_cast<char>(Serial.read());
        if (c == '\r') continue;
        if (c != '\n') {
            if (length + 1 < sizeof line) line[length++] = c;
            continue;
        }
        line[length] = '\0';
        length = 0;
        run_command(line);
    }
}
