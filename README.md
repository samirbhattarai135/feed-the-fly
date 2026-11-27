# feed-the-fly

A handheld ESP32 that runs a real piece of fruit-fly brain. The sugar and bitter taste circuit that
drives feeding, wired as the FlyWire connectome maps it, is simulated in real time in fixed point.
Press the sugar button and the fly on the OLED sticks out its tongue as the feeding motor neuron
(MN9) fires faster; a buzzer clicks on every MN9 spike, like the audio monitor on an electrophysiology
rig. Press bitter and the tongue goes back in.

<!-- headline:begin -->

573 real neurons and 29,263 connections run at 14,117 steps/s on a 240 MHz ESP32 under the heaviest stimulus (real time needs 10,000). 25 of 25 grid cells agree with Brian2 within 2 standard errors (largest 1.68), and the device's spike traces are identical to the golden model's.

<!-- headline:end -->

<p align="center"><img src="docs/demo.gif" width="320" alt="Pressing the red sugar button steps sugar from 0 to 200 Hz and the fly's tongue grows; pressing the blue bitter button then steps bitter up to 200 Hz and MN9 falls to single digits"></p>

Red button: sugar. Blue button: bitter. The GIF runs at 1.5x speed with no sound; the
[30 s video with sound](docs/demo.mp4) has the buzzer clicking on every MN9 spike. The yellow top
band is part of this two-colour SSD1306 module, not a drawing.

## How it works

An interactive version of this section, with sliders and clickable diagrams, is in
[`docs/architecture.html`](docs/architecture.html). Download it and open it in a browser; it works
offline. The figures below are static copies made by `tools/export_figures.py`.

### Taste in, tongue out

A fly tastes with gustatory receptor neurons (GRNs). Sugar GRNs drive a few hundred neurons that end at
MN9, the motor neuron that pushes out the proboscis (the fly's tongue). Bitter GRNs suppress it. The
device runs that circuit and shows the MN9 firing rate as tongue length and buzzer clicks.

![21 sugar and 21 bitter taste neurons feed 530 interneurons that drive MN9](docs/img/idea.svg)

### From a brain map to a chip

The laptop builds the circuit and proves it correct; the ESP32 only runs it.

![Pipeline: FlyWire v630, Brian2 baseline, golden model, extraction, C engine, ESP32](docs/img/pipeline.svg)

1. **Source model.** Shiu et al. 2024: leaky integrate-and-fire neurons on the FlyWire v630 connectome,
   run in Brian2 with the 21 sugar and 21 bitter taste neurons as Poisson inputs.
2. **Brian2 baseline.** `pipeline/baseline.py` runs that model in floating point on all 127,400 neurons,
   with fixed seeds: a sugar dose-response and a 5 x 5 sugar x bitter grid, 30 trials each.
3. **Golden model.** `pipeline/golden.py` reimplements the neuron in integer arithmetic (Q16.16 voltages,
   Q2.30 decay coefficients, one xorshift32 stream per input neuron). `docs/SPEC.md` defines it down to
   the rounding.
4. **Extraction.** The golden model runs on the whole brain. Every neuron that ever spikes under the test
   stimuli, plus the 42 inputs, becomes the circuit the device runs. A neuron that never spikes sends
   nothing, so leaving it out changes nothing.
5. **C engine.** `engine/` is plain C11, no allocation, no globals. A generated header holds the
   connectome as CSR tables. The same file builds on the host for tests and on the ESP32.
6. **ESP32.** Both cores step the circuit in real time; buttons set the taste rates; the OLED and buzzer
   show MN9.

### One neuron

Each neuron has two numbers: `v`, the voltage above rest, and `g`, the synaptic input. An input spike adds
to `g`, `g` pushes `v` up, and both leak back to zero. Above 7 mV the neuron spikes, resets to 0 and
ignores all input for 2.1 ms. The plot is the real fixed-point update with the real constants: orange is
`v`, purple is `g`, the dashed line is the threshold, grey bands are the rest after each spike.

![Voltage and input of one neuron over 40 ms, with three spikes](docs/img/neuron.svg)

### One step of the whole circuit

Every 0.1 ms all 573 neurons advance together, in the same phase order as Brian2. A spike reaches its
targets 18 steps (1.8 ms) later through a ring of 18 spike lists. Each taste neuron draws one random number
per step from its own `xorshift32` stream, so the same seed gives the same spikes on the laptop and on
the chip.

![The five phases of one step: integrate, threshold, deliver, taste input, reset](docs/img/step_phases.svg)

### Two cores, one step

One core managed 4,751 steps/s under maximum sugar; real time needs 10,000. The engine now splits the
neurons, not the time: core 1 owns the lower 48% (with all 42 taste neurons), core 0 the rest. Within a
step each core writes only its own neurons, and the only wait is that a core may not start step `t`
until the other has finished step `t - 4`. The spikes are bit-identical to the one-core result. A
lower-priority UI task redraws the screen every 40 ms; its frame rate under full brain load has not been
measured. The figure is a schematic, not to scale.

![Two-core timeline: part 0 on core 1, part 1 on core 0, UI task in the gaps](docs/img/two_cores.svg)

## Results

Every number below is generated by `tools/results_md.py` from `results/*.json` and the generated
header. A test fails if this block is stale.

<!-- results:begin -->

### The circuit on the device

|  |  |
|---|---|
| Neurons | 573 (21 sugar GRNs, 21 bitter GRNs, the rest interneurons and motor neurons) |
| Connections | 29,263 |
| MN9 neuron index | 568 |
| Taste levels (Hz) | 0, 50, 70, 110, 200 |
| Tongue full scale | 93 Hz (mean MN9 rate at sugar 200 Hz, 30 trials) |
| Connectome SHA-256 | `0d77639d3c0fa07c...` |

### Taste levels

The five levels each button steps through. Level 0 is 0 Hz and level 4 is 200 Hz; the middle three are the sugar rates where Brian2's MN9 rate reaches 25, 50 and 75% of its value at 200 Hz.

| Level | Sugar Hz | Brian2 MN9 Hz (mean) | SEM | Trials |
|---|---|---|---|---|
| 0 | 0 | 0.0 | 0.00 | 30 |
| 1 | 50 | 19.8 | 1.10 | 30 |
| 2 | 70 | 48.8 | 0.87 | 30 |
| 3 | 110 | 72.6 | 1.25 | 30 |
| 4 | 200 | 94.7 | 0.76 | 30 |

### Golden model against Brian2

The fixed-point golden model on the 25-cell sugar x bitter level grid, 30 trials per cell, compared with Brian2's float model on the full brain.

| Check | Result |
|---|---|
| Cells within the 3.1 SE gate (Bonferroni) | 25 of 25 |
| Cells within 2 SE | 25 of 25 |
| Largest distance | 1.68 SE |
| Active-set Jaccard, mean (min) | 0.939 (0.865) |

A perfect model is expected to fail about 1 of 25 cells at 2 SE by chance. Distance is the mean difference over the combined standard error.

<details><summary>All 25 cells</summary>

| Sugar Hz | Bitter Hz | Brian2 MN9 Hz | Golden MN9 Hz | SE distance | Jaccard |
|---|---|---|---|---|---|
| 0 | 0 | 0.0 +/- 0.00 | 0.0 +/- 0.00 | 0.00 | 1.000 |
| 0 | 50 | 0.0 +/- 0.00 | 0.0 +/- 0.00 | 0.00 | 0.897 |
| 0 | 70 | 0.0 +/- 0.00 | 0.0 +/- 0.00 | 0.00 | 0.904 |
| 0 | 110 | 0.0 +/- 0.00 | 0.0 +/- 0.00 | 0.00 | 0.944 |
| 0 | 200 | 0.0 +/- 0.00 | 0.0 +/- 0.00 | 0.00 | 0.989 |
| 50 | 0 | 20.3 +/- 1.16 | 18.1 +/- 1.08 | 1.37 | 0.911 |
| 50 | 50 | 1.0 +/- 0.31 | 0.8 +/- 0.23 | 0.43 | 0.910 |
| 50 | 70 | 0.1 +/- 0.05 | 0.1 +/- 0.06 | 0.85 | 0.912 |
| 50 | 110 | 0.0 +/- 0.00 | 0.0 +/- 0.00 | 0.00 | 0.885 |
| 50 | 200 | 0.0 +/- 0.00 | 0.0 +/- 0.00 | 0.00 | 0.933 |
| 70 | 0 | 49.5 +/- 0.90 | 48.1 +/- 1.07 | 0.98 | 0.972 |
| 70 | 50 | 11.9 +/- 0.93 | 13.4 +/- 1.17 | 0.96 | 0.968 |
| 70 | 70 | 3.4 +/- 0.50 | 3.7 +/- 0.55 | 0.40 | 0.944 |
| 70 | 110 | 0.2 +/- 0.12 | 0.1 +/- 0.08 | 0.46 | 0.865 |
| 70 | 200 | 0.0 +/- 0.00 | 0.0 +/- 0.00 | 0.00 | 0.917 |
| 110 | 0 | 71.3 +/- 0.88 | 70.7 +/- 0.98 | 0.48 | 0.957 |
| 110 | 50 | 46.7 +/- 1.29 | 45.4 +/- 0.91 | 0.84 | 0.955 |
| 110 | 70 | 28.0 +/- 0.95 | 26.5 +/- 1.09 | 1.06 | 0.963 |
| 110 | 110 | 4.8 +/- 0.59 | 4.4 +/- 0.42 | 0.51 | 0.899 |
| 110 | 200 | 0.1 +/- 0.06 | 0.0 +/- 0.03 | 1.03 | 0.936 |
| 200 | 0 | 92.8 +/- 0.77 | 92.9 +/- 0.83 | 0.15 | 0.980 |
| 200 | 50 | 78.2 +/- 0.85 | 76.7 +/- 1.01 | 1.08 | 0.961 |
| 200 | 70 | 71.8 +/- 0.85 | 72.3 +/- 1.00 | 0.41 | 0.965 |
| 200 | 110 | 50.4 +/- 1.12 | 48.9 +/- 1.19 | 0.96 | 0.964 |
| 200 | 200 | 8.9 +/- 0.61 | 10.4 +/- 0.65 | 1.68 | 0.934 |

</details>

### Subcircuit membership

The subcircuit is the set of neurons that spiked when the golden model ran on the full 127k-neuron brain. Held-out runs use seeds the build never saw, and count spikes from neurons outside the subcircuit.

| Runs | Scope | Seeds | Outside spikes, grid | Outside spikes, switching |
|---|---|---|---|---|
| Build | grid 5 trials x 25 cells; switching 20 scripts | seeds 1000..1004 per cell; 5000..5019 | - | - |
| Held-out set 1 | grid 2 trials x 25 cells; switching 10 scripts | 9000,9001 per cell; 9000..9009 | 6 in 50 s (0.12/s) | 1 in 10 s (0.1/s) |
| Held-out set 2 | grid 2 trials x 25 cells; switching 10 scripts | 9500,9501 per cell; 9500..9509 | 1 in 50 s (0.02/s) | 0 in 10 s (0.0/s) |

Held-out set 1 was scored against the earlier 566-neuron circuit. It found 7 neurons the build missed, and they were folded into the circuit. Held-out set 2 was not folded in: it gave 0.02 outside spikes per simulated second on the grid and 0.0 on switching.

### On the ESP32

ESP32-WROOM-32 at 240 MHz with the OLED, buttons and buzzer attached. Real time needs 10,000 steps/s (0.1 ms per step).

| Stimulus | Steps/s | Real-time margin | Duty at real time | Live, 60 s with OLED |
|---|---|---|---|---|
| silent | 25,483 | 2.5x | 39% | - |
| sugar 200 Hz | 14,117 | 1.4x | 70% | 718-741 per mille, 0 ms dropped |
| bitter 200 Hz | 18,188 | 1.8x | 54% | 586-589 per mille, 0 ms dropped |
| both 200 Hz | 14,849 | 1.5x | 67% | 681-711 per mille, 0 ms dropped |

Speed-up at sugar 200 Hz:

| Change | Steps/s | Neurons |
|---|---|---|
| single core, first device bench | 4,751 | 534 |
| after carry-free integrate | 6,535 | 534 |
| two cores, contiguous split, per-step barrier | 9,900 | 534 |
| two cores with slack ring | 10,100 | 534 |
| with -O2 and inlining forced | 11,897 | 534 |
| two cores, tables in RAM, 48/52 neuron split | 14,117 | 573 |

The device traces match the golden traces line for line: sugar200 (3933 lines), switching (2843 lines), long20k (13391 lines).

<!-- results:end -->

Brian2 dose-response, MN9 rate against sugar rate with bitter at 0, with the five taste levels marked
(`tools/plot_dose.py`, from the per-trial values in `results/baseline.json`):

![MN9 rate against sugar rate](docs/dose_response.svg)

Brian2 mean MN9 rate over the 5 x 5 taste grid (rows: sugar, columns: bitter). The golden model's
values and the per-cell differences are in the table above.

![Brian2 MN9 rate over the sugar x bitter grid](docs/img/grid_brian2.svg)

<p>
<img src="docs/img/esp32_speed.svg" width="49%" alt="ESP32 steps per second: no taste 25,483, max sugar 14,117, max bitter 18,188, both max 14,849; real time is 10,000">
<img src="docs/img/speed_history.svg" width="49%" alt="Max-sugar speed history from 4,751 to 14,117 steps per second">
</p>

Left: ESP32 speed on the final circuit; the dashed line is real time. Right: how the max-sugar speed
grew. The first five bars were measured on the 534-neuron draft circuit, the last on the final 573.

## Verification

The layers are defined in `docs/SPEC.md` section 7a. Exact checks come first, statistical checks after.

![Four checks: C engine on laptop and on ESP32 equal golden bit for bit; golden matches Brian2; the 573 neurons match the full brain](docs/img/verification.svg)

1. **Host bit-exactness.** The C engine and the Python golden model print the same spike list on every
   step and the same CRC-32 of the full neuron state, for every script in `tests/scripts/`.
2. **Device bit-exactness.** Traces captured from the ESP32 over serial (`tools/capture_trace.py`)
   match the golden traces line for line on the `sugar200`, `switching` and `long20k` scripts.
3. **Behaviour.** Golden against Brian2 on the 5x5 sugar x bitter grid: mean MN9 rate within 3.1
   standard errors in every cell, and within 2 in every cell as well. The gate is 3.1 because it was
   chosen as a Bonferroni correction over 25 cells.
4. **Membership.** The golden model on the full brain, with seeds the extraction never saw, counts spikes
   from neurons outside the circuit.

## Hardware

ESP32-WROOM-32 DevKit, SSD1306 128x64 I2C OLED (SDA 21, SCL 22), two pushbuttons (sugar on GPIO 32,
bitter on GPIO 33, each to GND), an active buzzer on GPIO 25, and the DevKit's BOOT button (GPIO 0)
to reset both tastes. Wiring and notes: [`firmware/WIRING.md`](firmware/WIRING.md). Firmware design:
[`firmware/README.md`](firmware/README.md).

The screen has the fly on the left with a tongue proportional to the smoothed MN9 rate, a scrolling
spike raster on the right (one row per neuron, sugar inputs on top, MN9 at the bottom), and a status
line such as `S:110 B:0 MN9:72Hz`. Each button press steps that taste to the next level and wraps to 0.

## Build and flash

Needs `arduino-cli`, the `esp32:esp32` core (tested with 3.3.10), and the Adafruit SSD1306 and GFX
libraries. From the repo root:

```
arduino-cli compile --fqbn esp32:esp32:esp32 --warnings all --library engine firmware/feed_the_fly
arduino-cli upload  --fqbn esp32:esp32:esp32:UploadSpeed=115200 -p /dev/cu.usbserial-XXXX firmware/feed_the_fly
```

Upload at 115200: the default 921600 failed on the test board's USB-serial adapter. After flashing,
serial at 115200 accepts `PING`, `RUN` (trace) and `BENCH` (see `firmware/README.md`).

## Reproduce

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pipeline.connectome          # download the data, check SHA-256
.venv/bin/python -m pipeline.baseline dose       # Brian2 dose-response (slow)
.venv/bin/python -m pipeline.baseline grid       # Brian2 5x5 grid (slow)
.venv/bin/python -m pipeline.baseline write      # results/baseline.json
.venv/bin/python -m pipeline.compare --baseline results/baseline.json --out results/golden.json
.venv/bin/python -m pipeline.codegen             # regenerate engine/src/fly_connectome.* from the pinned circuit
.venv/bin/python -m unittest discover -s tests -t .
FLY_HEAVY=1 .venv/bin/python -m unittest discover -s tests -t .   # adds the full-brain membership test
.venv/bin/python tools/plot_dose.py && .venv/bin/python tools/results_md.py   # figure and README block
```

`pipeline/extract.py` and `pipeline/membership.py` rebuild the circuit itself; their usage is in their
docstrings. The ESP32 benchmark and trace capture need a board and are not part of the test suite.

## Limits

- Brian2 here is 2.11.0. The paper used 2.5.1.
- Brian2 seeds are reproducible only with a fresh process per condition. Reusing one process across
  conditions changed results for the same seed.
- The circuit is not exactly closed. On the second held-out set the golden model on the full brain still
  produced a small rate of spikes from neurons outside it (see the membership table). The first held-out
  set found 7 missing neurons, which were then added.
- The extraction used 5 full-brain trials per grid cell, not 30, to fit an 8 GB machine.
- The v630 license is inferred from the v783 release (see Credits).
- This is Shiu et al.'s LIF abstraction of the connectome, not fly physiology. The signs of synapses are
  predicted, and a fly's behavior is not read off a motor neuron's rate.
- Power was not measured.
- Device speed was measured with `BENCH` and a 60 s live run on one board.

## Layout

| Path | What |
|---|---|
| `docs/SPEC.md` | the neuron arithmetic, shared by the Python golden model and the C engine |
| `docs/architecture.html` | interactive architecture page (offline, no network); `docs/img/` holds its figures as SVG |
| `pipeline/` | Python: data fetch, Brian2 baseline, golden model, extraction, code generation, comparison |
| `engine/` | plain C11 engine laid out as an Arduino library, with the generated connectome |
| `firmware/feed_the_fly/` | ESP32 sketch: buttons, OLED, buzzer, tasks |
| `tools/` | serial trace capture, README, plot and figure generators |
| `tests/` | host differential tests, comparison and membership checks, README freshness |
| `results/` | every number this project quotes, one JSON file per milestone |

## Credits and license

The model is Shiu et al., "A Drosophila computational brain model reveals sensorimotor processing",
*Nature* 634, 210-219 (2024), github.com/philshiu/Drosophila_brain_model.
The connectome is FlyWire (Dorkenwald et al., *Nature* 2024, doi:10.1038/s41586-024-07558-y;
Schlegel et al., *Nature* 2024). Neurotransmitter predictions, which set each neuron's sign, are from
Eckstein et al. (*Cell* 2024).

FlyWire connectivity data is released under CC BY 4.0 (Zenodo doi:10.5281/zenodo.10676866, the v783
record). This project uses the v630 snapshot that Shiu et al. ship. No separate license record for
v630 was found, so CC BY 4.0 for v630 is an inference from the v783 release. The generated
`engine/src/fly_connectome.*` files are a filtered subset of that data (selected neurons, signed
synapse counts) and are distributed under CC BY 4.0 with this attribution. The code is MIT
(`LICENSE`).
