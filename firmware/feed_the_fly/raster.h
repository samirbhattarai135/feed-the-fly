// Scrolling spike raster: one pixel column per UI frame, newest on the right.
#ifndef FTF_RASTER_H
#define FTF_RASTER_H

#include <Adafruit_SSD1306.h>
#include <stdint.h>

#include "config.h"

class Raster {
public:
    void push(uint64_t row_bits);
    // Draws kPanelWidth columns by FLY_RASTER_ROWS rows with its top-left at (x, y).
    void draw(Adafruit_GFX &gfx, int x, int y) const;

private:
    uint64_t columns_[kPanelWidth] = {};
    int newest_ = kPanelWidth - 1;
};

#endif
