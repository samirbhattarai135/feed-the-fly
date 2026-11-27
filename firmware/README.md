# Firmware

Arduino sketch for the ESP32 DevKit. Needs the `esp32:esp32` core (tested with 3.3.10), Adafruit
SSD1306 and Adafruit GFX, and the repo's `engine/` folder as an Arduino library (which also holds the generated `fly_connectome.*`).

```
arduino-cli compile --fqbn esp32:esp32:esp32 --warnings all --library engine firmware/feed_the_fly
```

Run from the repo root.

Wiring is in `WIRING.md`.

## How it runs

| Task | Core | Priority | Job |
|---|---|---|---|
| `brain` (`brain_task.cpp`) | 1 | 3 | Catch-up loop against `esp_timer_get_time()`: 10 engine steps per elapsed millisecond, so fly time equals wall time. Runs part 0 of every step (the lower 48% of neurons, including all input neurons and their random draws). Never sleeps inside a batch; sleeps one tick only when nothing is due. If it falls more than 50 ms behind it drops the backlog and counts the lost milliseconds (`dropped_ms`). |
| `brain2` (`brain_task.cpp`) | 0 | 4 | Runs part 1 of every step. Sleeps until the brain task notifies it at the start of each 1 ms batch. A part may run up to `FLY_SKEW_STEPS - 1` steps ahead of the other; that is the only wait. |
| `ui` (`ui_task.cpp`) | 0 | 2 | Every 40 ms: poll buttons, hand taste levels to the brain, draw the OLED. It gets core 0 whenever `brain2` sleeps. |
| `loop` (`.ino`) | 1 | 1 | Serial commands (trace, benchmark). Idle otherwise. |

The MN9 count, raster bits and buzzer are read after both parts finish a batch. Taste levels are applied
between batches, never while a part is stepping (`fly_engine.h` documents the rules).

The tasks share one struct, `Snapshot` (`snapshot.h`), behind one spinlock. The brain writes the
smoothed MN9 rate, raster bits and step counter, and reads back the taste levels the UI wants. The
UI takes a copy and clears the raster bits it has drawn, so no spike falls between frames.

| File | Job |
|---|---|
| `config.h` | pins and every tuning constant |
| `rate_filter.h`, `press.h` | Arduino-free logic: exponential rate filter (tau 100 ms), press debounce, level cycling |
| `buttons.*` | pushbutton and BOOT polling |
| `buzzer.*` | one click per MN9 spike, set high for a 1 ms batch and low at the next |
| `display.*`, `raster.*`, `fly_sprite.h` | OLED rendering |
| `snapshot.*` | shared struct |
| `brain_task.*` | the simulation task |
| `trace_mode.*` | serial commands |

## Screen

Left 64 x 56: the fly, with a tongue whose length is proportional to the smoothed MN9 rate.
Right 64 x 56: a spike raster, one row per `fly_raster_row[]` entry (sugar GRNs on top, MN9 at the
bottom), one column per frame, newest on the right. Bottom 8 px: `S:100 B:0 MN9:42Hz`. Press a button to
step that taste through `fly_level_hz[]`; BOOT sets both to 0.

## Serial: trace and benchmark (115200 baud)

```
PING                           -> FTF 1 <connectome version> <sha256> N=<neurons>
RUN <seed> <steps> <n_events>  then n lines  E <t> <sugar_hz> <bitter_hz>
                               -> S and H lines of SPEC section 7, then DONE
BENCH                          -> steps/s and real-time duty for silent, sugar max, bitter max and both,
                                  with per-core work and wait %, plus the live brain duty, then DONE
LIVE <sugar_lvl> <bitter_lvl> <seconds>
                               -> forces the taste levels on the running brain and prints
                                  LIVE t=<s> duty_permille=<n> dropped_ms=<n> every 5 s, then DONE
```

RUN and BENCH use the same two-core stepping as the live brain (`brain_run_steps`).

The brain task parks while a command uses the engine and restarts it afterwards. Host side:

```
.venv/bin/python tools/capture_trace.py tests/scripts/<name>.json --port /dev/cu.usbserial-XXXX --out device_<name>.txt
diff device_<name>.txt <golden trace>
```

## Host check

```
c++ -std=c++17 -Wall -Wextra -o /tmp/host_check firmware/tests/host_check.cpp && /tmp/host_check
```

## Flashing

```
arduino-cli compile --fqbn esp32:esp32:esp32 --library engine firmware/feed_the_fly
arduino-cli upload  --fqbn esp32:esp32:esp32:UploadSpeed=115200 -p /dev/cu.usbserial-XXXX firmware/feed_the_fly
```

The default upload speed (921600) failed on the test board's USB-serial adapter. 115200 works.
