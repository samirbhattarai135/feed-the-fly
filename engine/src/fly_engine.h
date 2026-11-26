/* Fixed-point leaky integrate-and-fire engine for the FlyWire feeding subcircuit.
 * The arithmetic is defined in docs/SPEC.md; the Python golden model implements the same spec. */
#ifndef FLY_ENGINE_H
#define FLY_ENGINE_H

#include <stdint.h>
#include "fly_connectome.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    int32_t  v[FLY_N_NEURONS];              /* Q16.16 mV relative to rest */
    int32_t  g[FLY_N_NEURONS];              /* Q16.16 mV */
    uint8_t  refractory_left[FLY_N_NEURONS];
    uint32_t rng[FLY_N_INPUTS];
    uint32_t p_sugar;                       /* per-step event probability * 2^32 */
    uint32_t p_bitter;
    uint16_t ring[FLY_DELAY_STEPS][FLY_N_NEURONS];
    uint16_t ring_len[FLY_DELAY_STEPS];
    uint32_t step;
} fly_engine;

void fly_engine_init(fly_engine *engine, uint32_t seed);

/* Rates in Hz, 0..1000. Takes effect from the next step's draws. */
void fly_engine_set_input_hz(fly_engine *engine, uint16_t sugar_hz, uint16_t bitter_hz);

/* Advances one 0.1 ms step. Returns how many neurons spiked; *spiked points at their indices in
 * ascending order, valid until the next call. */
uint16_t fly_engine_step(fly_engine *engine, const uint16_t **spiked);

/* IEEE CRC-32 of the neuron state, as defined in docs/SPEC.md section 7. */
uint32_t fly_engine_state_crc32(const fly_engine *engine);

#ifdef __cplusplus
}
#endif

#endif
