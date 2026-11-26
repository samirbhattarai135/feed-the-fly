// Touch pads and the BOOT button: boot calibration, tap detection, taste levels.
#ifndef FTF_TOUCH_H
#define FTF_TOUCH_H

#include "snapshot.h"

// Samples both pads untouched (keep fingers off at power-up). Takes about 100 ms.
void touch_begin();

// Poll once per frame. Taps cycle a taste through fly_level_hz[]; BOOT resets both to 0.
// Returns the new levels.
Levels touch_poll(Levels current);

#endif
