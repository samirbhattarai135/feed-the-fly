// The real-time neural simulation: 1 ms of fly time per 1 ms of wall time. Each step is split between two
// cores: part 0 runs on the brain task (core 1), part 1 on a helper task (core 0), with one spin barrier per step.
#ifndef FTF_BRAIN_TASK_H
#define FTF_BRAIN_TASK_H

#include "fly_engine.h"

void brain_start();

// Trace and benchmark modes borrow the engine. Lending parks the brain task at a 1 ms boundary
// (buzzer off) and returns the engine; reclaiming makes the brain re-initialise it and resume.
fly_engine *brain_lend_engine();
void brain_reclaim_engine();


// Runs n (at most FLY_DELAY_STEPS - 1) steps of a lent engine across both cores; read each step's spikes with
// fly_engine_spikes(). Only for the borrower between brain_lend_engine() and brain_reclaim_engine().
void brain_run_steps(fly_engine *engine, uint32_t n);

// Per-core time inside brain_run_steps since the last reset, in CPU cycles: useful work and waiting at the
// barrier. Index 0 is the brain core, 1 the helper core.
struct BrainCoreStats {
    uint32_t work_cycles[2];
    uint32_t wait_cycles[2];
};
void brain_stats_reset();
BrainCoreStats brain_stats();

// Re-applies the RAM copy of the connection tables after the borrower called fly_engine_init().
void brain_use_ram_tables(fly_engine *engine);

// Overrides the touch levels (indices into fly_level_hz) until released with -1; for the LIVE command.
void brain_force_levels(int sugar, int bitter);

#endif
