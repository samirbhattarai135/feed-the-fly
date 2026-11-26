#include "raster.h"

void Raster::push(uint64_t row_bits) {
    newest_ = (newest_ + 1) % kPanelWidth;
    columns_[newest_] = row_bits;
}

void Raster::draw(Adafruit_GFX &gfx, int x, int y) const {
    for (int c = 0; c < kPanelWidth; ++c) {
        uint64_t bits = columns_[(newest_ + 1 + c) % kPanelWidth];
        while (bits) {
            const int row = __builtin_ctzll(bits);
            bits &= bits - 1;
            gfx.drawPixel(x + c, y + row, SSD1306_WHITE);
        }
    }
}
