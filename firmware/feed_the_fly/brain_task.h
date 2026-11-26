// The real-time neural simulation: 1 ms of fly time per 1 ms of wall time, pinned to core 1.
#ifndef FTF_BRAIN_TASK_H
#define FTF_BRAIN_TASK_H

#include "fly_engine.h"

void brain_start();

// Trace and benchmark modes borrow the engine. Lending parks the brain task at a 1 ms boundary
// (buzzer off) and returns the engine; reclaiming makes the brain re-initialise it and resume.
fly_engine *brain_lend_engine();
void brain_reclaim_engine();

#endif
