/* Fixed-point LIF engine; arithmetic defined in docs/SPEC.md sections 2 to 4 and 7.
 * C11, no malloc, no globals. step() uses about FLY_N_NEURONS * 10 bytes of stack. */
#include <string.h>

#include "fly_engine.h"
#include "fly_math.h"

void fly_engine_init(fly_engine *e, uint32_t seed) {
    memset(e, 0, sizeof *e);
    for (uint32_t k = 0; k < FLY_N_INPUTS; k++) e->rng[k] = fly_input_seed(seed, k);
}

void fly_engine_set_input_hz(fly_engine *e, uint16_t sugar_hz, uint16_t bitter_hz) {
    e->p_sugar = fly_p_from_hz(sugar_hz);
    e->p_bitter = fly_p_from_hz(bitter_hz);
}

/* Decay coefficients as distances from 1.0 (Q2.30), pre-multiplied by 4 (see fly_math.h). */
#define K_E4N (-4 * ((1 << 30) - FLY_A_M))
#define K_F4N (-4 * ((1 << 30) - FLY_A_S))
#define K_C4 (4 * FLY_C_VG)
_Static_assert(FLY_A_M > 0 && FLY_A_S > 0 && FLY_C_VG >= 0 && (1 << 30) - FLY_A_M > 0 && (1 << 30) - FLY_A_S > 0,
               "coefficients must be in (0, 1)");
_Static_assert((1 << 30) - FLY_A_M < (1 << 29) && (1 << 30) - FLY_A_S < (1 << 29) && FLY_C_VG < (1 << 29),
               "coefficients must fit the 4x pre-multiply");
/* With A_M + C_VG < 1.0 the new v always fits int32, so the SPEC's sat32 on it never fires. */
_Static_assert((int64_t)FLY_A_M + FLY_C_VG <= (1 << 30) - 1, "v update could saturate");

/* Steps 1 and 2: integrate, then threshold; both read the pre-delivery state, so one pass. Kept out of
 * line so the compiler keeps this loop's few live values in registers instead of spilling them. */
__attribute__((noinline)) static uint16_t integrate_and_threshold(fly_engine *e, uint16_t *fired) {
    uint16_t n_fired = 0;
    int32_t *const v_arr = e->v, *const g_arr = e->g;
#pragma GCC unroll 4
    for (int i = 0; i < FLY_N_NEURONS; i++) {
        int32_t v = v_arr[i], g = g_arr[i];
        if (__builtin_expect((v | g) == 0, 0)) {
            /* rshift30(0) == 0 and 0 <= V_TH, so integrating is a no-op. A refractory neuron always has
             * v == g == 0 (reset zeroes both, deliveries to it are discarded, only input neurons get
             * events and their refractory is 0), so only its countdown needs work. */
            if (e->refractory_left[i] > 0) e->refractory_left[i]--;
            continue;
        }
        __asm__("" : "+r"(v), "+r"(g)); /* keep the multiplies below the test; GCC hoists them otherwise */
        /* v != 0 or g != 0 implies refractory_left == 0, by the same invariant. */
        const int32_t v_new = (int32_t)((uint32_t)v + fly_dv(v, g, K_C4, K_E4N));
        v_arr[i] = v_new;
        const int32_t g_new = (int32_t)((uint32_t)g + fly_dg(g, K_F4N));
        g_arr[i] = g_new;
        if (__builtin_expect(v_new > FLY_V_TH, 0)) fired[n_fired++] = (uint16_t)i;
    }
    return n_fired;
}

/* Step 3a: deliver the slot written D steps ago. Deliveries to a refractory target are discarded (SPEC 3a).
 * Exact path: sums stay int64 until the single sat32 per target, so order does not matter. */
__attribute__((noinline)) static void deliver_exact(fly_engine *e, uint32_t slot) {
    int64_t sum[FLY_N_NEURONS] = {0};
    for (uint16_t s = 0; s < e->ring_len[slot]; s++) {
        const uint16_t pre = e->ring[slot][s];
        for (uint32_t c = fly_row_ptr[pre]; c < fly_row_ptr[pre + 1]; c++)
            sum[fly_col[c]] += fly_mul32(fly_count[c], FLY_W_SYN);
    }
    /* Second walk applies each target's full sum once (later hits see the zeroed entry), so only
     * touched targets are visited. */
    for (uint16_t s = 0; s < e->ring_len[slot]; s++) {
        const uint16_t pre = e->ring[slot][s];
        for (uint32_t c = fly_row_ptr[pre]; c < fly_row_ptr[pre + 1]; c++) {
            const uint16_t j = fly_col[c];
            if (e->refractory_left[j] == 0) e->g[j] = fly_sat32((int64_t)e->g[j] + sum[j]);
            sum[j] = 0;
        }
    }
}

/* Fast path: add each connection straight into g, wrapping, and note whether any single add overflowed
 * int32. If none did, every partial sum was in range, so the final value is g + sum and sat32 would not
 * have fired: the result equals deliver_exact. If one did, undo every add (wrapping adds are exactly
 * reversible) and take the exact path. Overflow needs |g| near 2^31, so the undo is never seen in a
 * valid run; it is kept so the engine is exact for any int32 state. */
static inline int32_t delivery_weight(uint32_t c) { return (int32_t)fly_count[c] * FLY_W_SYN; }

__attribute__((noinline, unused)) static int deliver_wrapping(fly_engine *e, uint32_t slot) {
    int32_t *const g = e->g;
    const uint8_t *const r = e->refractory_left;
    const uint16_t n_pre = e->ring_len[slot];
    uint32_t overflow = 0;
    for (uint16_t s = 0; s < n_pre; s++) {
        const uint16_t pre = e->ring[slot][s];
        for (uint32_t c = fly_row_ptr[pre]; c < fly_row_ptr[pre + 1]; c++) {
            const uint16_t j = fly_col[c];
            if (r[j] != 0) continue; /* refractory targets discard deliveries (SPEC 3a) */
            const uint32_t before = (uint32_t)g[j], x = (uint32_t)delivery_weight(c), after = before + x;
            overflow |= (before ^ after) & (x ^ after);
            g[j] = (int32_t)after;
        }
    }
    if ((overflow >> 31) == 0) return 1;
    for (uint16_t s = 0; s < n_pre; s++) {
        const uint16_t pre = e->ring[slot][s];
        for (uint32_t c = fly_row_ptr[pre]; c < fly_row_ptr[pre + 1]; c++) {
            const uint16_t j = fly_col[c];
            if (r[j] == 0) g[j] = (int32_t)((uint32_t)g[j] - (uint32_t)delivery_weight(c));
        }
    }
    return 0;
}

static void deliver(fly_engine *e, uint32_t slot) {
#ifndef FLY_FORCE_EXACT_DELIVERY
    if (deliver_wrapping(e, slot)) return;
#endif
    deliver_exact(e, slot);
}

uint16_t fly_engine_step(fly_engine *e, const uint16_t **spiked) {
    uint16_t fired[FLY_N_NEURONS];

    const uint16_t n_fired = integrate_and_threshold(e, fired);
    const uint32_t slot = e->step % FLY_DELAY_STEPS;

    if (e->ring_len[slot]) deliver(e, slot);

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
