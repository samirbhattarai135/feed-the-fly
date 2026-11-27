/* Unit tests for the integer helpers in engine/src/fly_math.h. Needs no connectome. */
#include <stdio.h>

#include "fly_math.h"

static int failures;
#define CHECK(cond)                                                      \
    do {                                                                 \
        if (!(cond)) {                                                   \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);       \
            failures++;                                                  \
        }                                                                \
    } while (0)

int main(void) {
    /* rshift30: round half up on the 2^30 scale, floor on negatives */
    CHECK(fly_rshift30(0) == 0);
    CHECK(fly_rshift30((int64_t)1 << 30) == 1);
    CHECK(fly_rshift30(-((int64_t)1 << 30)) == -1);
    CHECK(fly_rshift30(((int64_t)1 << 29) - 1) == 0);
    CHECK(fly_rshift30((int64_t)1 << 29) == 1);            /* +0.5 rounds up */
    CHECK(fly_rshift30(-((int64_t)1 << 29)) == 0);         /* -0.5 rounds up to 0 */
    CHECK(fly_rshift30(-((int64_t)1 << 29) - 1) == -1);
    CHECK(fly_rshift30(-1) == 0);
    CHECK(fly_rshift30(3 * ((int64_t)1 << 29)) == 2);      /* 1.5 -> 2 */
    CHECK(fly_rshift30(-3 * ((int64_t)1 << 29)) == -1);    /* -1.5 -> -1 */

    CHECK(fly_sat32(0) == 0);
    CHECK(fly_sat32(INT32_MAX) == INT32_MAX);
    CHECK(fly_sat32((int64_t)INT32_MAX + 1) == INT32_MAX);
    CHECK(fly_sat32(INT64_MAX) == INT32_MAX);
    CHECK(fly_sat32(INT32_MIN) == INT32_MIN);
    CHECK(fly_sat32((int64_t)INT32_MIN - 1) == INT32_MIN);
    CHECK(fly_sat32(INT64_MIN) == INT32_MIN);

    CHECK(fly_p_from_hz(200) == 85899346u);
    CHECK(fly_p_from_hz(0) == 0u);
    CHECK(fly_p_from_hz(1000) == 429496730u);

    /* xorshift32 from state 1 (Marsaglia 13/17/5) */
    uint32_t x = 1;
    CHECK(fly_xorshift32(&x) == 270369u);
    CHECK(fly_xorshift32(&x) == 67634689u);
    CHECK(fly_xorshift32(&x) == 2647435461u);
    CHECK(x == 2647435461u);

    CHECK(fly_input_seed(0, 0) == 0x9E3779B9u);
    CHECK(fly_input_seed(1, 0) == (uint32_t)(2654435761u + 0x9E3779B9u));

    CHECK(fly_crc32_update(0, (const uint8_t *)"123456789", 9) == 0xCBF43926u);
    uint32_t c = fly_crc32_update(0, (const uint8_t *)"1234", 4);
    CHECK(fly_crc32_update(c, (const uint8_t *)"56789", 5) == 0xCBF43926u);

    /* the carry-free integrate must equal the plain int64 formulation over the whole int32 range */
    uint32_t rng = 12345;
    for (int n = 0; n < 2000000; n++) {
        int32_t v = (int32_t)fly_xorshift32(&rng), g = (int32_t)fly_xorshift32(&rng);
        if (n % 4 == 1) v = (n & 8) ? INT32_MAX : INT32_MIN;
        if (n % 4 == 2) g = (n & 8) ? INT32_MAX : INT32_MIN;
        if (n % 4 == 3) { v >>= 16; g >>= 20; }
        const int32_t e = (int32_t)(fly_xorshift32(&rng) & 0x1FFFFFFF);         /* E = 1 - A_M */
        const int32_t f = (int32_t)(fly_xorshift32(&rng) & 0x1FFFFFFF);         /* F = 1 - A_S */
        int32_t c = (int32_t)(fly_xorshift32(&rng) & 0x1FFFFFFF);
        if (c > (1 << 30) - 1 - ((1 << 30) - e)) c = (1 << 30) - 1 - ((1 << 30) - e); /* keep A_M + C < 1 */
        if (c < 0) c = 0;
        const int32_t am = (1 << 30) - e, as = (1 << 30) - f;
        const int32_t v_new = (int32_t)((uint32_t)v + fly_dv(v, g, 4 * c, -4 * e));
        const int32_t g_new = (int32_t)((uint32_t)g + fly_dg(g, -4 * f));
        if (v_new != fly_sat32(fly_rshift30((int64_t)v * am + (int64_t)g * c))) { failures++; printf("FAIL v n=%d\n", n); break; }
        if (g_new != fly_sat32(fly_rshift30((int64_t)g * as))) { failures++; printf("FAIL g n=%d\n", n); break; }
    }

    printf(failures ? "%d FAILED\n" : "all unit tests passed\n", failures);
    return failures != 0;
}
