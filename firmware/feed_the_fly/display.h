// OLED composition: fly sprite with tongue (left), spike raster (right), status line (bottom).
#ifndef FTF_DISPLAY_H
#define FTF_DISPLAY_H

#include "snapshot.h"

// Returns false if nothing acknowledges the OLED address on I2C.
bool display_begin();
void display_render(const Snapshot &snapshot);

#endif
