/* Integer helpers shared by the engine and its unit tests. Defined in docs/SPEC.md sections 2, 3, 7. */
#ifndef FLY_MATH_H
#define FLY_MATH_H

#include <stddef.h>
#include <stdint.h>

/* rshift30 needs a floor shift on negative int64. C leaves >> on negatives implementation-defined,
 * so refuse to compile where it is not arithmetic (GCC, Clang and MSVC all are). */
_Static_assert((((int64_t)-3) >> 1) == -2, "arithmetic right shift required");

static inline __attribute__((always_inline)) int64_t fly_rshift30(int64_t x) { return (x + ((int64_t)1 << 29)) >> 30; }

static inline __attribute__((always_inline)) int32_t fly_sat32(int64_t x) {
    return x > INT32_MAX ? INT32_MAX : (x < INT32_MIN ? INT32_MIN : (int32_t)x);
}

static inline __attribute__((always_inline)) uint32_t fly_xorshift32(uint32_t *state) {
    uint32_t x = *state;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    return *state = x;
}

/* hz is clamped to 1000 (probability 0.1 per step). */
static inline __attribute__((always_inline)) uint32_t fly_p_from_hz(uint32_t hz) {
    if (hz > 1000) hz = 1000;
    return (uint32_t)((((uint64_t)hz << 32) + 5000) / 10000);
}

/* Per-input RNG seed, SPEC section 3. */
static inline __attribute__((always_inline)) uint32_t fly_input_seed(uint32_t base_seed, uint32_t k) {
    uint32_t s = (uint32_t)((uint64_t)base_seed * 2654435761u) + (k + 1u) * 0x9E3779B9u;
    return s ? s : 1u;
}

/* Streaming IEEE CRC-32 (reflected, poly 0xEDB88320); start with crc = 0. Nibble table keeps it small. */
static inline __attribute__((always_inline)) uint32_t fly_crc32_update(uint32_t crc, const uint8_t *data, size_t len) {
    static const uint32_t nibble[16] = {
        0x00000000u, 0x1DB71064u, 0x3B6E20C8u, 0x26D930ACu, 0x76DC4190u, 0x6B6B51F4u, 0x4DB26158u, 0x5005713Cu,
        0xEDB88320u, 0xF00F9344u, 0xD6D6A3E8u, 0xCB61B38Cu, 0x9B64C2B0u, 0x86D3D2D4u, 0xA00AE278u, 0xBDBDF21Cu};
    crc = ~crc;
    while (len--) {
        crc ^= *data++;
        crc = (crc >> 4) ^ nibble[crc & 15u];
        crc = (crc >> 4) ^ nibble[crc & 15u];
    }
    return ~crc;
}

/* 32x32 -> 64 multiply; lets GCC on Xtensa emit mull/mulsh instead of a __muldi3 call. */
static inline __attribute__((always_inline)) int64_t fly_mul32(int32_t a, int32_t b) { return (int64_t)a * (int64_t)b; }

/* Integrate without a 64-bit carry chain. With A = 2^30 - E, rshift30(v * A + g * C) is exactly
 * v + rshift30(g * C - v * E): adding v * 2^30 never changes the rounding. Coefficients below 2^29 can
 * be pre-multiplied by 4, and then, for a product p = x * k (k4 = 4k, 0 <= |k| < 2^29):
 *   mulsh(x, k4) = floor(p / 2^30)            the integer part, one multiply
 *   mull(x, k4) >> 2 = p mod 2^30             the fraction, one multiply and one shift
 * so the sum of two products is   hi_a + hi_b + ((frac_a + frac_b + 2^29) >> 30)   (the fractions add to
 * less than 3 * 2^30, so they fit uint32). On Xtensa this is about 20 instructions and no branch. */
static inline __attribute__((always_inline)) int32_t fly_prod_hi(int32_t x, int32_t k4) { return (int32_t)(((int64_t)x * k4) >> 32); }
static inline __attribute__((always_inline)) uint32_t fly_prod_lo(int32_t x, int32_t k4) { return (uint32_t)((int64_t)x * k4); }

/* rshift30(g * C - v * E), given C4 = 4C and E4N = -4E; result is mod 2^32 (caller adds v). */
static inline __attribute__((always_inline)) uint32_t fly_dv(int32_t v, int32_t g, int32_t c4, int32_t e4n) {
    const uint32_t frac = (fly_prod_lo(g, c4) >> 2) + (fly_prod_lo(v, e4n) >> 2) + (1u << 29);
    return (uint32_t)fly_prod_hi(g, c4) + (uint32_t)fly_prod_hi(v, e4n) + (frac >> 30);
}

/* rshift30(-g * F), given F4N = -4F; result is mod 2^32 (caller adds g). */
static inline __attribute__((always_inline)) uint32_t fly_dg(int32_t g, int32_t f4n) {
    return (uint32_t)fly_prod_hi(g, f4n) + (fly_prod_lo(g, f4n) >> 31);
}

#endif
