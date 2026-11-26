/* Host benchmark: bench <steps>; prints one JSON object with steps/s for silence and sugar 200 Hz. */
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#include "fly_engine.h"

static double run_once(fly_engine *e, uint16_t sugar_hz, long steps, unsigned long *spikes) {
    fly_engine_init(e, 1);
    fly_engine_set_input_hz(e, sugar_hz, 0);
    const uint16_t *s;
    unsigned long total = 0;
    for (long t = 0; t < 2000; t++) fly_engine_step(e, &s); /* warm up into steady state */
    struct timespec a, b;
    clock_gettime(CLOCK_MONOTONIC, &a);
    for (long t = 0; t < steps; t++) total += fly_engine_step(e, &s);
    clock_gettime(CLOCK_MONOTONIC, &b);
    *spikes = total;
    return steps / ((b.tv_sec - a.tv_sec) + (b.tv_nsec - a.tv_nsec) * 1e-9);
}

/* Best of 7: the host is shared with other work, so the fastest run is the least disturbed. */
static double run(fly_engine *e, uint16_t sugar_hz, long steps, unsigned long *spikes) {
    double best = 0;
    for (int i = 0; i < 7; i++) {
        const double r = run_once(e, sugar_hz, steps, spikes);
        if (r > best) best = r;
    }
    return best;
}

int main(int argc, char **argv) {
    const long steps = argc > 1 ? strtol(argv[1], NULL, 10) : 200000;
    static fly_engine e;
    unsigned long sp_silent, sp_sugar;
    const double silent = run(&e, 0, steps, &sp_silent);
    const double sugar = run(&e, 200, steps, &sp_sugar);
    printf("{\"steps\": %ld, \"silence_steps_per_s\": %.0f, \"sugar200_steps_per_s\": %.0f, "
           "\"silence_spikes_per_step\": %.4f, \"sugar200_spikes_per_step\": %.4f}\n",
           steps, silent, sugar, (double)sp_silent / steps, (double)sp_sugar / steps);
    return 0;
}
