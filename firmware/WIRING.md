# Wiring

ESP32-WROOM-32 DevKit. Everything runs from the 3.3 V rail.

| Part | Pin | GPIO | Notes |
|---|---|---|---|
| SSD1306 128x64 OLED (I2C 0x3C) | SDA | 21 | |
| | SCL | 22 | 400 kHz |
| | VCC / GND | 3V3 / GND | |
| Sugar touch pad | T9 | 32 | bare copper pad or foil, wire straight to the pin |
| Bitter touch pad | T8 | 33 | same |
| Active buzzer, + side | | 25 | 3.3 V drive; the buzzer's other side to GND |
| BOOT button | | 0 | on the DevKit; resets both tastes to 0 |

No servo. No Wi-Fi or Bluetooth.

Touch pads: keep fingers off both pads while powering up. The firmware samples each pad for about
100 ms at boot and sets its touch threshold from that baseline and its noise. Long wires add
capacitance and lower the baseline, which the calibration absorbs; keep them short anyway.

Buzzer: it must be an **active** buzzer (it has its own oscillator). The firmware drives the pin
high for one millisecond per MN9 spike. If your buzzer draws more than about 12 mA, put an NPN
transistor between GPIO 25 and the buzzer.
