/* Fixed-point leaky integrate-and-fire engine for the FlyWire feeding subcircuit.
 * The arithmetic is defined in docs/SPEC.md; the Python golden model implements the same spec. */
#ifndef FLY_ENGINE_H
#define FLY_ENGINE_H

#include <stddef.h>
#include <stdint.h>
#include "fly_connectome.h"

#ifdef __cplusplus
extern "C" {
#endif

/* The neurons are split into FLY_N_PARTS contiguous index ranges; part p owns [lo(p), lo(p + 1)).
 * Within a step each part only writes its own neurons, which is what lets two cores share one step. */
#define FLY_N_PARTS 2
/* First neuron of part 1: the middle, but part 0 must own every input neuron. */
#define FLY_PART_SPLIT (FLY_N_NEURONS / 2 > FLY_N_INPUTS ? FLY_N_NEURONS / 2 : FLY_N_INPUTS)

typedef struct {
    int32_t  v[FLY_N_NEURONS];              /* Q16.16 mV relative to rest */
    int32_t  g[FLY_N_NEURONS];              /* Q16.16 mV */
    uint8_t  refractory_left[FLY_N_NEURONS];
    uint32_t rng[FLY_N_INPUTS];
    uint32_t p_sugar;                       /* per-step event probability * 2^32 */
    uint32_t p_bitter;
    uint16_t ring[FLY_DELAY_STEPS][FLY_N_NEURONS];
    uint16_t ring_len[FLY_DELAY_STEPS];
    uint32_t step;                          /* steps completed; set by part 0's commit */
    /* Private to fly_engine.c from here on. */
    uint32_t row_ptr[FLY_N_NEURONS + 1];    /* copy of the CSR row pointers */
    uint32_t row_split[FLY_N_NEURONS];      /* first connection of each row whose target is in part 1 */
    const uint16_t *col;                    /* CSR tables: flash by default, or a caller's RAM copy */
    const int16_t *count;
    uint16_t fired[FLY_N_NEURONS];          /* each part's spike list lives at the start of its range */
    uint16_t n_fired[2][FLY_N_PARTS];       /* indexed by step parity: a part may run one step ahead */
} fly_engine;

void fly_engine_init(fly_engine *engine, uint32_t seed);

/* Rates in Hz, 0..1000. Takes effect from the next step's draws. */
void fly_engine_set_input_hz(fly_engine *engine, uint16_t sugar_hz, uint16_t bitter_hz);

/* Advances one 0.1 ms step. Returns how many neurons spiked; *spiked points at their indices in
 * ascending order, valid until the next call. */
uint16_t fly_engine_step(fly_engine *engine, const uint16_t **spiked);

/* Bytes of RAM that fly_engine_use_ram_tables() needs (the connection tables, about 100 KB). The tables are
 * `const` data in flash behind a small cache, so a RAM copy makes spike delivery much faster on the ESP32.
 * Optional: results are identical either way. Call after fly_engine_init(), which resets to the flash
 * tables. `buffer` must be 4-byte aligned, stay valid while the engine runs, and is filled here. */
size_t fly_engine_ram_tables_bytes(void);
void fly_engine_use_ram_tables(fly_engine *engine, void *buffer);

/* Split stepping. fly_engine_step() is exactly: for each part, integrate then deliver; then, for each
 * part, commit. Two threads may each run one part's three calls for step `step` (= engine->step on
 * entry), if they follow these rules:
 *   - a barrier between every part's deliver and every part's commit of the same step (the one per
 *     step that is needed; a part may run ahead into the next step's integrate and deliver);
 *   - set_input_hz and fly_engine_init only while no part is stepping;
 *   - `step` is the same number for all parts; engine->step becomes step + 1 in part 0's commit.
 * Part 0 draws all the input neurons' random numbers (they are the lowest indices). */
void fly_engine_part_integrate(fly_engine *engine, unsigned part, uint32_t step);
void fly_engine_part_deliver(fly_engine *engine, unsigned part, uint32_t step);
void fly_engine_part_commit(fly_engine *engine, unsigned part, uint32_t step);

/* Spikes of an earlier step (ascending), valid for the last FLY_DELAY_STEPS - 1 completed steps. */
uint16_t fly_engine_spikes(const fly_engine *engine, uint32_t step, const uint16_t **spiked);

/* IEEE CRC-32 of the neuron state, as defined in docs/SPEC.md section 7. */
uint32_t fly_engine_state_crc32(const fly_engine *engine);

#ifdef __cplusplus
}
#endif

#endif
