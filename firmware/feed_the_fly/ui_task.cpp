#include "ui_task.h"

#include <Arduino.h>

#include "config.h"
#include "display.h"
#include "snapshot.h"
#include "buttons.h"

static void ui_main(void *) {
    Levels levels = snapshot_ui_get_levels();
    TickType_t wake = xTaskGetTickCount();
    for (;;) {
        levels = buttons_poll(levels);
        snapshot_ui_set_levels(levels);
        display_render(snapshot_ui_take());
        vTaskDelayUntil(&wake, pdMS_TO_TICKS(kFramePeriodMs));
    }
}

void ui_start() {
    xTaskCreatePinnedToCore(ui_main, "ui", kUiStackBytes, nullptr, 2, nullptr, kUiCore);
}
