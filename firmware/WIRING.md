# Wiring

ESP32-WROOM-32 DevKit. Everything runs from the 3.3 V rail.

| Part | Pin | GPIO | Notes |
|---|---|---|---|
| SSD1306 128x64 OLED (I2C 0x3C) | SDA | 21 | |
| | SCL | 22 | 400 kHz |
| | VCC / GND | 3V3 / GND | |
| Sugar pushbutton | | 32 | pin to one leg, other leg to GND; internal pull-up, pressed = LOW |
| Bitter pushbutton | | 33 | same |
| Active buzzer, + side | | 25 | 3.3 V drive; the buzzer's other side to GND |
| BOOT button | | 0 | on the DevKit; resets both tastes to 0 |

No servo. No Wi-Fi or Bluetooth.

Buttons: no external resistor. The firmware enables the internal pull-up and counts a press after the pin
has stayed LOW for 20 ms. Each press steps that taste to the next level and wraps to 0.

Buzzer: it must be an **active** buzzer (it has its own oscillator). The firmware drives the pin
high for one millisecond per MN9 spike. If your buzzer draws more than about 12 mA, put an NPN
transistor between GPIO 25 and the buzzer.
