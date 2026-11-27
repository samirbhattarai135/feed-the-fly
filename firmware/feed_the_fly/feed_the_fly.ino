// feed-the-fly: a handheld running a real piece of the fruit-fly feeding circuit.
// Brain on core 1, UI on core 0, serial trace and benchmark commands on the loop task.
#include "brain_task.h"
#include "buzzer.h"
#include "config.h"
#include "display.h"
#include "snapshot.h"
#include "buttons.h"
#include "trace_mode.h"
#include "ui_task.h"

// Trace and benchmark call fly_engine_step() from the loop task, which needs about 6 KB of stack.
SET_LOOP_TASK_STACK_SIZE(16 * 1024);

void setup() {
    setCpuFrequencyMhz(240);
    Serial.setRxBufferSize(4096);
    Serial.begin(kSerialBaud);
    // Wi-Fi and Bluetooth are never initialised, so their radios stay off.

    snapshot_init();
    buzzer_begin();
    buttons_begin();
    if (!display_begin()) Serial.println("ERR OLED not found at 0x3C; running headless");

    brain_start();
    ui_start();
}

void loop() {
    trace_mode_poll();
    vTaskDelay(1);
}
