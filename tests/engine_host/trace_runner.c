/* Host trace runner: trace_runner <seed> <steps> [t:sugar_hz:bitter_hz ...]; prints SPEC section 7 trace.
 * Events must be given in ascending t. With FLY_TRACE_SKEW set, step t+1's integrate and deliver for part 0
 * run before part 1's commit of step t, the interleaving the two-core firmware allows. */
#include <stdio.h>
#include <stdlib.h>

#include "fly_engine.h"

static long event_time(const char *arg) {
    long t = -1;
    sscanf(arg, "%ld", &t);
    return t;
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: %s seed steps [t:sugar_hz:bitter_hz ...]\n", argv[0]);
        return 2;
    }
    const uint32_t seed = (uint32_t)strtoul(argv[1], NULL, 10);
    const long steps = strtol(argv[2], NULL, 10);
    int next_arg = 3;

    const int skew = getenv("FLY_TRACE_SKEW") != NULL;
    int ahead = 0;
    static fly_engine engine; /* ~30 KB, keep off the stack */
    fly_engine_init(&engine, seed);

    for (long t = 0; t < steps; t++) {
        while (next_arg < argc) {
            long et;
            unsigned sugar, bitter;
            if (sscanf(argv[next_arg], "%ld:%u:%u", &et, &sugar, &bitter) != 3) {
                fprintf(stderr, "bad event '%s'\n", argv[next_arg]);
                return 2;
            }
            if (et > t) break;
            fly_engine_set_input_hz(&engine, (uint16_t)sugar, (uint16_t)bitter);
            next_arg++;
        }
        const uint16_t *spiked;
        uint16_t n;
        if (!skew) {
            n = fly_engine_step(&engine, &spiked);
        } else {
            const uint32_t step = engine.step;
            if (!ahead) {
                fly_engine_part_integrate(&engine, 0, step);
                fly_engine_part_deliver(&engine, 0, step);
            }
            ahead = 0;
            fly_engine_part_integrate(&engine, 1, step);
            fly_engine_part_deliver(&engine, 1, step);
            fly_engine_part_commit(&engine, 0, step);
            const int next_has_event = next_arg < argc && event_time(argv[next_arg]) == t + 1;
            if (t + 1 < steps && (t + 1) % 1000 != 0 && !next_has_event) {
                fly_engine_part_integrate(&engine, 0, step + 1);
                fly_engine_part_deliver(&engine, 0, step + 1);
                ahead = 1;
            }
            fly_engine_part_commit(&engine, 1, step);
            n = fly_engine_spikes(&engine, step, &spiked);
        }
        if (n) {
            printf("S %ld", t);
            for (uint16_t s = 0; s < n; s++) printf(" %u", spiked[s]);
            putchar('\n');
        }
        if ((t + 1) % 1000 == 0 || t + 1 == steps) printf("H %ld %08x\n", t, fly_engine_state_crc32(&engine));
    }
    return 0;
}
