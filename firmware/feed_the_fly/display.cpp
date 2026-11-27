#include "display.h"

#include <Adafruit_SSD1306.h>
#include <Wire.h>

#include "config.h"
#include "fly_sprite.h"
#include "raster.h"

static Adafruit_SSD1306 oled(kOledWidth, kOledHeight, &Wire, -1, kI2cClockHz, kI2cClockHz);
static Raster raster;
static bool is_oled_ready = false;  // the Adafruit buffer exists only after a successful begin()

constexpr int kFlyX = 0;
constexpr int kFlyY = (kPanelHeight - kFlyHeight) / 2;
constexpr int kMouthX = kFlyX + kFlyMouthX;
constexpr int kMouthY = kFlyY + kFlyMouthY;
constexpr int kTongueTipRadius = 2;
constexpr int kTongueMaxLength = kPanelWidth - 1 - kTongueTipRadius - kMouthX;

bool display_begin() {
    Wire.begin(kPinSda, kPinScl);
    Wire.setClock(kI2cClockHz);
    // Adafruit's begin() only fails on allocation, so probe the address first.
    Wire.beginTransmission(kOledAddress);
    if (Wire.endTransmission() != 0) return false;
    if (!oled.begin(SSD1306_SWITCHCAPVCC, kOledAddress)) return false;
    oled.clearDisplay();
    oled.display();
    is_oled_ready = true;
    return true;
}

static void draw_fly(float mn9_rate_hz) {
    oled.drawXBitmap(kFlyX, kFlyY, kFlyBitmap, kFlyWidth, kFlyHeight, SSD1306_WHITE);

    float extension = mn9_rate_hz / kTongueFullScaleHz;
    if (extension > 1.0f) extension = 1.0f;
    const int length = static_cast<int>(extension * kTongueMaxLength + 0.5f);
    if (length <= 0) return;
    oled.fillRect(kMouthX + 1, kMouthY - 1, length, 2, SSD1306_WHITE);
    if (length > kTongueTipRadius) oled.fillCircle(kMouthX + length, kMouthY, kTongueTipRadius, SSD1306_WHITE);
}

static void draw_status(const Snapshot &snapshot) {
    char text[24];
    snprintf(text, sizeof text, "S:%u B:%u MN9:%uHz", fly_level_hz[snapshot.applied.sugar],
             fly_level_hz[snapshot.applied.bitter], static_cast<unsigned>(snapshot.mn9_rate_hz + 0.5f));
    oled.setTextSize(1);
    oled.setTextColor(SSD1306_WHITE);
    oled.setCursor(0, kPanelHeight);
    oled.print(text);
}

void display_render(const Snapshot &snapshot) {
    if (!is_oled_ready) return;
    raster.push(snapshot.raster_bits);
    oled.clearDisplay();
    draw_fly(snapshot.mn9_rate_hz);
    raster.draw(oled, kPanelWidth, 0);
    draw_status(snapshot);
    oled.display();
}
