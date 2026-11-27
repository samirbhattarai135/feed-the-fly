// The one struct shared between the brain task (core 1) and the UI task (core 0), behind one spinlock.
#ifndef FTF_SNAPSHOT_H
#define FTF_SNAPSHOT_H

#include <stdint.h>

#include "fly_connectome.h"

static_assert(FLY_RASTER_ROWS <= 64, "raster bits live in one uint64_t");

struct Levels {
    uint8_t sugar;   // index into fly_level_hz[]
    uint8_t bitter;
};

struct Snapshot {
    // Written by the brain task.
    uint32_t step;
    float mn9_rate_hz;       // smoothed
    uint64_t raster_bits;    // bit r set: raster row r spiked since the UI last took a snapshot
    uint16_t duty_permille;  // brain busy time / wall time
    uint32_t dropped_ms;     // fly time skipped because the brain fell behind
    Levels applied;          // taste levels the brain is running
};

void snapshot_init();

// Brain side: publish results, get back the levels the UI wants. ORs raster bits in.
Levels snapshot_brain_exchange(uint32_t step, float mn9_rate_hz, uint64_t new_raster_bits,
                               uint16_t duty_permille, uint32_t dropped_ms, Levels applied);

// UI side: copy out the snapshot and clear the accumulated raster bits.
Snapshot snapshot_ui_take();

void snapshot_ui_set_levels(Levels levels);
Levels snapshot_ui_get_levels();

// Brain's last published duty cycle, for the benchmark report.
uint16_t snapshot_duty_permille();


// Brain's dropped fly milliseconds so far.
uint32_t snapshot_dropped_ms();

#endif
