// Sugar and bitter pushbuttons and the BOOT button: debounce and taste levels.
#ifndef FTF_BUTTONS_H
#define FTF_BUTTONS_H

#include "snapshot.h"

// Sets the button pins to INPUT_PULLUP.
void buttons_begin();

// Poll once per frame. A press steps that taste through fly_level_hz[], wrapping to 0;
// BOOT resets both to 0. Returns the new levels.
Levels buttons_poll(Levels current);

#endif
