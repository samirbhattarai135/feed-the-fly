// OLED composition: fly sprite with tongue (left), spike raster (right), status line (bottom).
#ifndef FTF_DISPLAY_H
#define FTF_DISPLAY_H

#include "snapshot.h"

// Returns false if the OLED does not answer on I2C.
bool display_begin();
void display_render(const Snapshot &snapshot);

#endif
