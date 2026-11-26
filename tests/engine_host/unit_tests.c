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

    printf(failures ? "%d FAILED\n" : "all unit tests passed\n", failures);
    return failures != 0;
}
