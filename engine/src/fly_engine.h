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

/* First neuron of part 1 (part 0 must own every input neuron). Part 0 runs on the ESP32's brain core, which
 * also does the input draws, the serial loop and the readout, so it gets slightly under half the neurons:
 * 48% measured best on the 573-neuron circuit (steps/s at sugar_max: 51% 13.6k, 48% 14.1k, 45% 13.4k). */
#ifndef FLY_PART_SPLIT
#define FLY_PART_SPLIT (FLY_N_NEURONS * 48 / 100 > FLY_N_INPUTS ? FLY_N_NEURONS * 48 / 100 : FLY_N_INPUTS)
#endif

/* A part may run up to FLY_SKEW_STEPS - 1 steps ahead of the other, which lets uneven work (a burst of
 * deliveries on one side) average out instead of stalling the faster core at every step. */
#define FLY_SKEW_STEPS 4
#define FLY_RING_SLOTS (FLY_DELAY_STEPS + FLY_SKEW_STEPS)
#define FLY_PART_MAX (FLY_PART_SPLIT > FLY_N_NEURONS - FLY_PART_SPLIT ? FLY_PART_SPLIT : FLY_N_NEURONS - FLY_PART_SPLIT)

typedef struct {
    int32_t  v[FLY_N_NEURONS];              /* Q16.16 mV relative to rest */
    int32_t  g[FLY_N_NEURONS];              /* Q16.16 mV */
    uint8_t  refractory_left[FLY_N_NEURONS];
    uint32_t rng[FLY_N_INPUTS];
    uint32_t p_sugar;                       /* per-step event probability * 2^32 */
    uint32_t p_bitter;
    uint32_t step;                          /* steps completed; set by part 0 */
    /* Private to fly_engine.c from here on. */
    uint16_t ring[FLY_N_PARTS][FLY_RING_SLOTS][FLY_PART_MAX]; /* each part's spike list per step, slot = step % FLY_RING_SLOTS */
    uint16_t ring_len[FLY_N_PARTS][FLY_RING_SLOTS];
    uint32_t row_ptr[FLY_N_NEURONS + 1];    /* copy of the CSR row pointers */
    uint32_t row_split[FLY_N_NEURONS];      /* first connection of each row whose target is in part 1 */
    const uint16_t *col;                    /* CSR tables: flash by default, or a caller's RAM copy */
    const int16_t *count;
    uint16_t spike_out[FLY_N_NEURONS];      /* merged list returned by fly_engine_step() */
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

/* Split stepping. fly_engine_step() runs fly_engine_part_step() for part 0, then part 1. Two threads may
 * instead each run one part, for steps t = engine->step, t + 1, ..., if:
 *   - before a part begins step t, the other part has finished step t - FLY_SKEW_STEPS (the only wait; it
 *     protects the ring slot the part is about to reuse);
 *   - set_input_hz, init, use_ram_tables, fly_engine_spikes and state_crc32 are called only while neither
 *     part is stepping.
 * Part 0 draws all the input neurons' random numbers (they are the lowest indices) and sets engine->step
 * to step + 1; `step` must be the same number for both parts. */
void fly_engine_part_step(fly_engine *engine, unsigned part, uint32_t step);

/* Spikes of an earlier step in ascending order, copied to `out` (room for FLY_N_NEURONS). Valid for the
 * last FLY_SKEW_STEPS + FLY_DELAY_STEPS - 1 completed steps. Returns the count. */
uint16_t fly_engine_spikes(const fly_engine *engine, uint32_t step, uint16_t *out);

/* IEEE CRC-32 of the neuron state, as defined in docs/SPEC.md section 7. */
uint32_t fly_engine_state_crc32(const fly_engine *engine);

#ifdef __cplusplus
}
#endif

#endif
