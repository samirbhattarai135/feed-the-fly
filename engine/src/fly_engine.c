/* Fixed-point LIF engine; arithmetic defined in docs/SPEC.md sections 2 to 4 and 7.
 * C11, no malloc, no globals. step() uses about FLY_N_NEURONS * 10 bytes of stack. */
#include <string.h>

#include "fly_engine.h"
#include "fly_math.h"

/* 32x32 -> 64 multiply; lets GCC on Xtensa emit mull/mulsh instead of a __muldi3 call. */
static inline int64_t mul32(int32_t a, int32_t b) { return (int64_t)a * (int64_t)b; }

void fly_engine_init(fly_engine *e, uint32_t seed) {
    memset(e, 0, sizeof *e);
    for (uint32_t k = 0; k < FLY_N_INPUTS; k++) e->rng[k] = fly_input_seed(seed, k);
}

void fly_engine_set_input_hz(fly_engine *e, uint16_t sugar_hz, uint16_t bitter_hz) {
    e->p_sugar = fly_p_from_hz(sugar_hz);
    e->p_bitter = fly_p_from_hz(bitter_hz);
}

uint16_t fly_engine_step(fly_engine *e, const uint16_t **spiked) {
    uint16_t fired[FLY_N_NEURONS];
    uint16_t n_fired = 0;

    /* 1 and 2: integrate, then threshold. Both read the pre-delivery state, so one pass. */
    for (uint16_t i = 0; i < FLY_N_NEURONS; i++) {
        if (e->refractory_left[i] > 0) e->refractory_left[i]--;
        if (e->refractory_left[i] != 0) continue;
        const int32_t v = e->v[i], g = e->g[i];
        if ((v | g) == 0) continue; /* rshift30(0) == 0 and 0 <= V_TH, so integrating is a no-op */
        e->v[i] = fly_sat32(fly_rshift30(mul32(v, FLY_A_M) + mul32(g, FLY_C_VG)));
        e->g[i] = fly_sat32(fly_rshift30(mul32(g, FLY_A_S)));
        if (e->v[i] > FLY_V_TH) fired[n_fired++] = i;
    }

    /* 3a: deliver the slot written D steps ago. Sums stay int64 until the single sat32 per target. */
    const uint32_t slot = e->step % FLY_DELAY_STEPS;
    if (e->ring_len[slot]) {
        int64_t sum[FLY_N_NEURONS] = {0};
        for (uint16_t s = 0; s < e->ring_len[slot]; s++) {
            const uint16_t pre = e->ring[slot][s];
            for (uint32_t c = fly_row_ptr[pre]; c < fly_row_ptr[pre + 1]; c++)
                sum[fly_col[c]] += mul32(fly_count[c], FLY_W_SYN);
        }
        /* Second walk applies each target's full sum once (later hits see the zeroed entry),
         * so only touched targets are visited. */
        for (uint16_t s = 0; s < e->ring_len[slot]; s++) {
            const uint16_t pre = e->ring[slot][s];
            for (uint32_t c = fly_row_ptr[pre]; c < fly_row_ptr[pre + 1]; c++) {
                const uint16_t j = fly_col[c];
                /* Brian2 writes to g only when not refractory: deliveries to r[j] > 0 are discarded. */
                if (e->refractory_left[j] == 0) e->g[j] = fly_sat32((int64_t)e->g[j] + sum[j]);
                sum[j] = 0;
            }
        }
    }

    /* 3b: every input neuron draws every step, so streams stay aligned across rate changes. */
    for (uint16_t k = 0; k < FLY_N_INPUTS; k++) {
        const uint32_t p = k < FLY_N_SUGAR ? e->p_sugar : e->p_bitter;
        if (fly_xorshift32(&e->rng[k]) < p) e->v[k] = fly_sat32((int64_t)e->v[k] + FLY_W_POI);
    }

    /* 3c and 4: record this step's spikes, then reset them. */
    memcpy(e->ring[slot], fired, n_fired * sizeof fired[0]);
    e->ring_len[slot] = n_fired;
    for (uint16_t s = 0; s < n_fired; s++) {
        const uint16_t i = fired[s];
        e->v[i] = 0;
        e->g[i] = 0;
        e->refractory_left[i] = fly_refractory_steps[i];
    }
    e->step++;

    *spiked = e->ring[slot];
    return n_fired;
}

static uint32_t crc_int32s(uint32_t crc, const int32_t *a, uint16_t n) {
    for (uint16_t i = 0; i < n; i++) {
        const uint32_t u = (uint32_t)a[i];
        const uint8_t b[4] = {(uint8_t)u, (uint8_t)(u >> 8), (uint8_t)(u >> 16), (uint8_t)(u >> 24)};
        crc = fly_crc32_update(crc, b, 4);
    }
    return crc;
}

uint32_t fly_engine_state_crc32(const fly_engine *e) {
    uint32_t crc = crc_int32s(0, e->v, FLY_N_NEURONS);
    crc = crc_int32s(crc, e->g, FLY_N_NEURONS);
    return fly_crc32_update(crc, e->refractory_left, FLY_N_NEURONS);
}
