/* Prints a per-step state CRC after injecting extreme g values, so a build with the fast delivery path and a
 * build with -DFLY_FORCE_EXACT_DELIVERY can be compared (tests/test_engine.py). Exercises the overflow undo. */
#include <stdio.h>

#include "fly_engine.h"
#include "fly_math.h"

int main(void) {
    static fly_engine engine;
    fly_engine_init(&engine, 7);
    fly_engine_set_input_hz(&engine, 1000, 1000);
    uint32_t rng = 99;
    for (int i = 0; i < FLY_N_NEURONS; i++) {
        const uint32_t x = fly_xorshift32(&rng);
        engine.g[i] = (x & 1) ? (int32_t)(INT32_MAX - (x >> 20)) : (int32_t)(INT32_MIN + (x >> 20));
        engine.v[i] = (int32_t)(fly_xorshift32(&rng) >> 8) - (1 << 23);
    }
    for (int t = 0; t < 300; t++) {
        const uint16_t *spiked;
        const uint16_t n = fly_engine_step(&engine, &spiked);
        printf("%d %u %08x\n", t, n, fly_engine_state_crc32(&engine));
    }
    return 0;
}
