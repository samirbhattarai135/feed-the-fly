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
    for (uint32_t t = 0; t < steps; ++t) {
        while (next_event < event_count && events[next_event].t == t) {
            fly_engine_set_input_hz(engine, events[next_event].sugar_hz, events[next_event].bitter_hz);
            ++next_event;
        }
        const uint16_t *spiked;
        const uint16_t count = fly_engine_step(engine, &spiked);
        if (count) {
            out.text("S ");
            out.number(t);
            for (uint16_t k = 0; k < count; ++k) {
                out.put(' ');
                out.number(spiked[k]);
            }
            out.put('\n');
        }
        if (t % 1000 == 999 || t == steps - 1) {
            out.text("H ");
            out.number(t);
            out.put(' ');
            out.hex8(fly_engine_state_crc32(engine));
            out.put('\n');
        }
    }
    out.text("DONE\n");
    out.flush();
    brain_reclaim_engine();
}

// Runs the engine flat out for kBenchmarkMs and reports steps per second.
void bench_one(fly_engine *engine, const char *label, uint16_t sugar_hz, uint16_t bitter_hz) {
    fly_engine_init(engine, kBrainSeed);
    fly_engine_set_input_hz(engine, sugar_hz, bitter_hz);
    const int64_t start_us = esp_timer_get_time();
    uint32_t steps = 0;
    int64_t elapsed_us;
    do {
        for (int i = 0; i < 100; ++i) {
            const uint16_t *spiked;
            fly_engine_step(engine, &spiked);
        }
        steps += 100;
        elapsed_us = esp_timer_get_time() - start_us;
    } while (elapsed_us < static_cast<int64_t>(kBenchmarkMs) * 1000);
    const uint32_t steps_per_s = static_cast<uint32_t>(steps * 1000000LL / elapsed_us);
    // 10000 steps/s is real time; duty is the fraction of one core that real time would need.
    Serial.printf("BENCH %s steps_per_s=%u realtime_duty_pct=%u\n", label, static_cast<unsigned>(steps_per_s),
                  static_cast<unsigned>(10000ULL * 100 / (steps_per_s ? steps_per_s : 1)));
}

void run_benchmark() {
    Serial.printf("BENCH live_brain_duty_permille=%u\n", static_cast<unsigned>(snapshot_duty_permille()));
    fly_engine *engine = brain_lend_engine();
    bench_one(engine, "silent", 0, 0);
    bench_one(engine, "sugar_max", fly_level_hz[FLY_N_LEVELS - 1], 0);
    brain_reclaim_engine();
    Serial.println("DONE");
}

void run_command(const char *line) {
    unsigned seed, steps, event_count;
    if (strcmp(line, "PING") == 0) {
        send_banner();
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
