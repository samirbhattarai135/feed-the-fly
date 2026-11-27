/* Fixed-point LIF engine; arithmetic defined in docs/SPEC.md sections 2 to 4 and 7.
 * C11, no malloc, no globals. The step is split into per-part phases (see fly_engine.h) so two cores can
 * share it; fly_engine_step() runs the same phases in sequence. */
#include <string.h>

/* The Arduino toolchain builds with -Os, which stops inlining the integrate helpers and unrolls nothing; the
 * step loop is the whole workload, so ask GCC for speed here. (Clang ignores the pragma and is built -O2.) */
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize("O2")
#endif

#include "fly_engine.h"
#include "fly_math.h"

_Static_assert(FLY_PART_SPLIT >= FLY_N_INPUTS, "part 0 owns every input neuron, so it draws all the random numbers");

static inline uint16_t part_lo(unsigned part) { return part ? FLY_PART_SPLIT : 0; }
static inline uint16_t part_hi(unsigned part) { return part ? FLY_N_NEURONS : FLY_PART_SPLIT; }

void fly_engine_init(fly_engine *e, uint32_t seed) {
    memset(e, 0, sizeof *e);
    for (uint32_t k = 0; k < FLY_N_INPUTS; k++) e->rng[k] = fly_input_seed(seed, k);
    memcpy(e->row_ptr, fly_row_ptr, sizeof e->row_ptr);
    e->col = fly_col;
    e->count = fly_count;
    /* Columns are ascending within a row (SPEC section 5), so each row's part-1 targets are a suffix. */
    for (uint32_t i = 0; i < FLY_N_NEURONS; i++) {
        uint32_t c = e->row_ptr[i];
        while (c < e->row_ptr[i + 1] && fly_col[c] < FLY_PART_SPLIT) c++;
        e->row_split[i] = c;
    }
}

size_t fly_engine_ram_tables_bytes(void) { return (size_t)FLY_N_CONNECTIONS * (sizeof(uint16_t) + sizeof(int16_t)); }

void fly_engine_use_ram_tables(fly_engine *e, void *buffer) {
    uint16_t *col = (uint16_t *)buffer;
    int16_t *count = (int16_t *)(col + FLY_N_CONNECTIONS);
    memcpy(col, fly_col, sizeof fly_col);
    memcpy(count, fly_count, sizeof fly_count);
    e->col = col;
    e->count = count;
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
__attribute__((noinline)) static uint16_t integrate_and_threshold(fly_engine *e, uint16_t lo, uint16_t hi, uint16_t *fired) {
    int32_t *v_ptr = e->v + lo, *g_ptr = e->g + lo;
    uint8_t *r_ptr = e->refractory_left + lo;
    uint16_t *out = fired;
    for (int i = lo; i != hi; i++, v_ptr++, g_ptr++, r_ptr++) {
        int32_t v = *v_ptr, g = *g_ptr;
        if (__builtin_expect((v | g) == 0, 0)) {
            /* rshift30(0) == 0 and 0 <= V_TH, so integrating is a no-op. A refractory neuron always has
             * v == g == 0 (reset zeroes both, deliveries to it are discarded, only input neurons get
             * events and their refractory is 0), so only its countdown needs work. */
            if (*r_ptr > 0) (*r_ptr)--;
            continue;
        }
        __asm__("" : "+r"(v), "+r"(g)); /* keep the multiplies below the test; GCC hoists them otherwise */
        /* v != 0 or g != 0 implies refractory_left == 0, by the same invariant. */
        const int32_t v_new = (int32_t)((uint32_t)v + fly_dv(v, g, K_C4, K_E4N));
        *v_ptr = v_new;
        *g_ptr = (int32_t)((uint32_t)g + fly_dg(g, K_F4N));
        if (__builtin_expect(v_new > FLY_V_TH, 0)) *out++ = (uint16_t)i;
    }
    return (uint16_t)(out - fired);
}

/* Step 3a for the targets of one part: deliver the slot written D steps ago. Deliveries to a refractory
 * target are discarded (SPEC 3a). `first(pre)` and `last(pre)` bound the part's slice of row `pre`.
 * Exact path: sums stay int64 until the single sat32 per target, so order does not matter. */
static inline uint32_t slice_begin(const fly_engine *e, unsigned part, uint16_t pre) {
    return part ? e->row_split[pre] : e->row_ptr[pre];
}
static inline uint32_t slice_end(const fly_engine *e, unsigned part, uint16_t pre) {
    return part ? e->row_ptr[pre + 1] : e->row_split[pre];
}

__attribute__((noinline)) static void deliver_exact(fly_engine *e, unsigned part, uint32_t slot) {
    const uint16_t lo = part_lo(part);
    int64_t sum[FLY_PART_MAX] = {0};
    for (unsigned q = 0; q < FLY_N_PARTS; q++) {
        for (uint16_t s = 0; s < e->ring_len[q][slot]; s++) {
            const uint16_t pre = e->ring[q][slot][s];
            for (uint32_t c = slice_begin(e, part, pre); c < slice_end(e, part, pre); c++)
                sum[e->col[c] - lo] += fly_mul32(e->count[c], FLY_W_SYN);
        }
    }
    /* Second walk applies each target's full sum once (later hits see the zeroed entry), so only
     * touched targets are visited. */
    for (unsigned q = 0; q < FLY_N_PARTS; q++) {
        for (uint16_t s = 0; s < e->ring_len[q][slot]; s++) {
            const uint16_t pre = e->ring[q][slot][s];
            for (uint32_t c = slice_begin(e, part, pre); c < slice_end(e, part, pre); c++) {
                const uint16_t j = e->col[c];
                if (e->refractory_left[j] == 0) e->g[j] = fly_sat32((int64_t)e->g[j] + sum[j - lo]);
                sum[j - lo] = 0;
            }
        }
    }
}

/* Fast path: add each connection straight into g, wrapping, and note whether any single add overflowed
 * int32. If none did, every partial sum was in range, so the final value is g + sum and sat32 would not
 * have fired: the result equals deliver_exact. If one did, undo every add (wrapping adds are exactly
 * reversible) and take the exact path. Overflow needs |g| near 2^31, so the undo is never seen in a
 * valid run; it is kept so the engine is exact for any int32 state. */
static inline int32_t delivery_weight(const fly_engine *e, uint32_t c) { return (int32_t)e->count[c] * FLY_W_SYN; }

__attribute__((noinline, unused)) static int deliver_wrapping(fly_engine *e, unsigned part, uint32_t slot) {
    int32_t *const g = e->g;
    const uint8_t *const r = e->refractory_left;
    uint32_t overflow = 0;
    for (unsigned q = 0; q < FLY_N_PARTS; q++) {
        const uint16_t n_pre = e->ring_len[q][slot];
        for (uint16_t s = 0; s < n_pre; s++) {
            const uint16_t pre = e->ring[q][slot][s];
            for (uint32_t c = slice_begin(e, part, pre), c_end = slice_end(e, part, pre); c < c_end; c++) {
                const uint16_t j = e->col[c];
                if (r[j] != 0) continue; /* refractory targets discard deliveries (SPEC 3a) */
                const uint32_t before = (uint32_t)g[j], x = (uint32_t)delivery_weight(e, c), after = before + x;
                overflow |= (before ^ after) & (x ^ after);
                g[j] = (int32_t)after;
            }
        }
    }
    if ((overflow >> 31) == 0) return 1;
    for (unsigned q = 0; q < FLY_N_PARTS; q++) {
        const uint16_t n_pre = e->ring_len[q][slot];
        for (uint16_t s = 0; s < n_pre; s++) {
            const uint16_t pre = e->ring[q][slot][s];
            for (uint32_t c = slice_begin(e, part, pre), c_end = slice_end(e, part, pre); c < c_end; c++) {
                const uint16_t j = e->col[c];
                if (r[j] == 0) g[j] = (int32_t)((uint32_t)g[j] - (uint32_t)delivery_weight(e, c));
            }
        }
    }
    return 0;
}

static void deliver(fly_engine *e, unsigned part, uint32_t slot) {
#ifndef FLY_FORCE_EXACT_DELIVERY
    if (deliver_wrapping(e, part, slot)) return;
#endif
    deliver_exact(e, part, slot);
}

void fly_engine_part_step(fly_engine *e, unsigned part, uint32_t step) {
    const uint16_t lo = part_lo(part);
    const uint32_t slot = step % FLY_RING_SLOTS;

    /* 1 and 2: this part's spikes go straight into its ring slot. */
    const uint16_t n = integrate_and_threshold(e, lo, part_hi(part), e->ring[part][slot]);
    e->ring_len[part][slot] = n;

    /* 3a: the slot written D steps ago; before step D it is a not-yet-written slot, which is empty. */
    const uint32_t due = (step + FLY_RING_SLOTS - FLY_DELAY_STEPS) % FLY_RING_SLOTS;
    if (e->ring_len[0][due] | e->ring_len[1][due]) deliver(e, part, due);

    /* 3b: every input neuron draws every step, so streams stay aligned across rate changes. */
    if (part == 0) {
        for (uint16_t k = 0; k < FLY_N_INPUTS; k++) {
            const uint32_t p = k < FLY_N_SUGAR ? e->p_sugar : e->p_bitter;
            if (fly_xorshift32(&e->rng[k]) < p) e->v[k] = fly_sat32((int64_t)e->v[k] + FLY_W_POI);
        }
        e->step = step + 1;
    }

    /* 4: reset this part's spikers. */
    for (uint16_t s = 0; s < n; s++) {
        const uint16_t i = e->ring[part][slot][s];
        e->v[i] = 0;
        e->g[i] = 0;
        e->refractory_left[i] = fly_refractory_steps[i];
    }
}

uint16_t fly_engine_spikes(const fly_engine *e, uint32_t step, uint16_t *out) {
    const uint32_t slot = step % FLY_RING_SLOTS;
    uint16_t n = 0;
    for (unsigned part = 0; part < FLY_N_PARTS; part++) {
        memcpy(out + n, e->ring[part][slot], e->ring_len[part][slot] * sizeof out[0]);
        n = (uint16_t)(n + e->ring_len[part][slot]);
    }
    return n;
}

uint16_t fly_engine_step(fly_engine *e, const uint16_t **spiked) {
    const uint32_t step = e->step;
    for (unsigned part = 0; part < FLY_N_PARTS; part++) fly_engine_part_step(e, part, step);
    *spiked = e->spike_out;
    return fly_engine_spikes(e, step, e->spike_out);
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
