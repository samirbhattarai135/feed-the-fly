/* Host trace runner: trace_runner <seed> <steps> [t:sugar_hz:bitter_hz ...]; prints SPEC section 7 trace.
 * Events must be given in ascending t. With FLY_TRACE_SKEW set, the two parts step like the two-core
 * firmware: in chunks of up to 10 steps, with a pseudo-random choice of which part advances next, subject to
 * the rule in fly_engine.h (a part may begin step t only after the other has finished step t - FLY_SKEW_STEPS).
 * Chunks end before events and at state-hash steps, where both parts are idle. */
#include <stdio.h>
#include <stdlib.h>

#include "fly_engine.h"
#include "fly_math.h"

static long event_time(const char *arg) {
    long t = -1;
    sscanf(arg, "%ld", &t);
    return t;
}

/* Runs steps [first, first + n) with both parts interleaved at random; returns the largest lead seen. */
static int run_chunk_skewed(fly_engine *e, uint32_t first, uint32_t n, uint32_t *rng) {
    uint32_t done[2] = {first, first}; /* next step each part will run */
    int max_lead = 0;
    while (done[0] < first + n || done[1] < first + n) {
        int can[2];
        for (int p = 0; p < 2; p++) {
            const uint32_t t = done[p];
            can[p] = t < first + n && (t < first + FLY_SKEW_STEPS || done[1 - p] > t - FLY_SKEW_STEPS);
        }
        int pick;
        if (can[0] && can[1]) pick = (int)(fly_xorshift32(rng) & 1);
        else pick = can[0] ? 0 : 1;
        fly_engine_part_step(e, (unsigned)pick, done[pick]);
        done[pick]++;
        const int lead = (int)done[pick] - (int)done[1 - pick];
        if (lead > max_lead) max_lead = lead;
    }
    return max_lead;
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
    uint32_t schedule_rng = 12345;
    int max_lead = 0;

    static fly_engine engine; /* keep off the stack */
    fly_engine_init(&engine, seed);

    for (long t = 0; t < steps;) {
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
        long chunk = skew ? 10 : 1;
        if (steps - t < chunk) chunk = steps - t;
        if (1000 - t % 1000 < chunk) chunk = 1000 - t % 1000;
        if (next_arg < argc && event_time(argv[next_arg]) - t < chunk) chunk = event_time(argv[next_arg]) - t;

        if (skew) {
            const int lead = run_chunk_skewed(&engine, (uint32_t)t, (uint32_t)chunk, &schedule_rng);
            if (lead > max_lead) max_lead = lead;
        } else {
            const uint16_t *unused;
            fly_engine_step(&engine, &unused);
        }
        for (long i = 0; i < chunk; i++) {
            uint16_t spiked[FLY_N_NEURONS];
            const uint16_t n = fly_engine_spikes(&engine, (uint32_t)(t + i), spiked);
            if (n) {
                printf("S %ld", t + i);
                for (uint16_t s = 0; s < n; s++) printf(" %u", spiked[s]);
                putchar('\n');
            }
        }
        t += chunk;
        if (t % 1000 == 0 || t == steps) printf("H %ld %08x\n", t - 1, fly_engine_state_crc32(&engine));
    }
    if (skew) fprintf(stderr, "max lead %d\n", max_lead);
    return 0;
}
