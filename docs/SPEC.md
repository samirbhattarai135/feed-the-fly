# Engine specification

This file is the contract between the Python golden model (`pipeline/golden.py`) and the C engine
(`engine/src/fly_engine.c`). Both implement exactly what is written here. If they disagree, the spec
decides, and if the spec is ambiguous, fix the spec first.

The golden model and the C engine must agree **bit for bit**: the same spike list on every step and
the same state hash. Agreement with Brian2 is behavioural and statistical (see "Validation").

## 1. Source model

Shiu et al. 2024, *Nature* 634:210, `model.py` in github.com/philshiu/Drosophila_brain_model:

```
dv/dt = (v_0 - v + g) / t_mbr : volt (unless refractory)
dg/dt = -g / tau               : volt (unless refractory)
threshold: v > v_th        reset: v = v_rst; g = 0
synapse:   on_pre g += w, delay t_dly, w = (signed synapse count) * w_syn
input:     PoissonInput on v, N = 1, weight w_syn * f_poi, input neurons have refractory 0
```

| Parameter | Value |
|---|---|
| v_0 (rest), v_rst (reset) | -52 mV |
| v_th | -45 mV |
| t_mbr | 20 ms |
| tau | 5 ms |
| t_rfc | 2.2 ms (0 for input neurons) |
| t_dly | 1.8 ms |
| w_syn | 0.275 mV |
| f_poi | 250 |
| dt | 0.1 ms (Brian2 default; `model.py` does not set it) |

Input neurons are the 21 sugar GRNs and the 21 bitter GRNs listed in `pipeline/connectome.py`.
Both groups are **always** input neurons with refractory 0, even when their rate is 0. This matches
the device, where both tastes are always wired. The Brian2 baseline must call Shiu's `poi()` with
both lists in every condition, including rate 0.

## 2. Number formats

| Quantity | Type | Format |
|---|---|---|
| `v`, `g` | `int32` | Q16.16 millivolts, **relative to v_0** (so rest = 0, reset = 0, threshold = +7 mV) |
| coefficients `A_M`, `A_S`, `C_VG` | `int32` | Q2.30 |
| synapse count | `int16` | signed count (`Excitatory x Connectivity`), |count| <= 2358 |
| input probability | `uint32` | p * 2^32 |

Constants. The generator computes these once from the float parameters, and both implementations
read the generated values; they are never typed by hand.

```
a_m   = exp(-dt / t_mbr)                      a_s = exp(-dt / tau)
c_vg  = tau * (a_m - a_s) / (t_mbr - tau)     (exact linear solution of the v-g system)

A_M   = round(a_m  * 2^30)
A_S   = round(a_s  * 2^30)
C_VG  = round(c_vg * 2^30)
V_TH  = round(7      * 2^16)  = 458752
W_SYN = round(0.275  * 2^16)  = 18022
W_POI = round(68.75  * 2^16)  = 4505600
```

`round` is round-half-to-even on the float64 value (Python's built-in `round`).

Helpers, defined exactly:

```
rshift30(x) = (x + 2^29) >> 30        x is int64; >> is arithmetic (floor) shift
sat32(x)    = clamp(x, INT32_MIN, INT32_MAX)     x is int64
p_from_hz(hz) = (hz * 2^32 + 5000) // 10000      integer arithmetic, 0 <= hz <= 1000
```

## 3. Random input

There is one `xorshift32` state per input neuron k (k = 0..41, in neuron-index order: sugar
first, then bitter).

```
seed_k = (base_seed * 2654435761 + (k + 1) * 0x9E3779B9) mod 2^32;  if seed_k == 0: seed_k = 1
next(x): x ^= x << 13; x ^= x >> 17; x ^= x << 5   (all mod 2^32); return x
```

Every input neuron draws **once per step, every step, even at rate 0**, so the random streams stay
aligned when rates change. Input neuron k gets an event on a step when `next() < P`, where P is
the current sugar probability for sugar neurons and the bitter probability for bitter neurons.

## 4. One step

State per neuron i: `v[i]`, `g[i]`, `r[i]` (refractory steps left, uint8). Per-neuron constant:
`R[i]` (22 for ordinary neurons, 0 for input neurons). There is a ring of `D = 18` spike lists,
and a step counter t starting at 0. The initial state is all zeros, an empty ring and seeded RNGs.

Step t, in this order (it mirrors Brian2's schedule: groups, thresholds, synapses, resets):

1. **Integrate.** For each i: if `r[i] > 0`, then `r[i] -= 1`. Then, if `r[i] == 0`:
   ```
   v_new = sat32(rshift30(v*A_M + g*C_VG))     products in int64
   g_new = sat32(rshift30(g*A_S))
   ```
   using the old `v` and `g` on both lines. Otherwise `v` and `g` stay frozen.
2. **Threshold.** Neuron i spikes when `r[i] == 0 and v[i] > V_TH`. The spike list for step t
   is in ascending index order.
3. **Synapses.**
   a. Deliver ring slot `t mod D`, which holds the spikes from step t - D. For each neuron j
      **with `r[j] == 0`** (as step 1 left it), sum in int64 `count * W_SYN` over every connection
      from a neuron in that slot to j, then set `g[j] = sat32(g[j] + sum)`. The order of terms
      inside the sum does not matter. **Deliveries to a neuron with `r[j] > 0` are discarded.**
      Brian2 does the same: `g` is declared `(unless refractory)`, which makes every write to it,
      including `on_pre`, conditional on `not_refractory` (brian2/groups/neurongroup.py,
      `set_conditional_write`). Checked against Brian2 2.11 in a small deterministic network:
      spike lists are identical.
   b. Input. Take each input neuron k in order: draw, and on an event set
      `v[k] = sat32(v[k] + W_POI)`.
   c. Overwrite ring slot `t mod D` with this step's spike list.
4. **Reset.** For each neuron that spiked at step t: `v = 0`, `g = 0`, `r = R[i]`.
5. `t += 1`.

Result: with R = 22, a neuron that spikes at step s is frozen for steps s+1 to s+21 and integrates
again from step s+22. It starts that step at v = g = 0, so its earliest next spike is step s+23
(about 435 Hz at most). This matches Brian2's `timestep(t - lastspike) >= timestep(refractory)`;
R = 21 and R = 23 both disagree with Brian2. A spike at step s reaches its targets at step s+18.

`sat32` must never actually clip in a valid run, because Brian2 never saturates. The golden model
counts clipping events, and tests require that count to be zero.

A rate change set between steps takes effect on the next step's draws.

## 5. Generated connectome files

`pipeline/codegen.py` writes `engine/src/fly_connectome.h` (macros and `extern` declarations) and
`engine/src/fly_connectome.c` (data). No other file defines these values.

Taste levels (`fly_level_hz`), computed by `pipeline/baseline.py` from the Brian2 sugar
dose-response (0 to 200 Hz in steps of 10, bitter 0, 30 seeded trials):
- level 0 is 0 and level 4 is 200;
- levels 1, 2 and 3 are the sugar rates where mean MN9 reaches 25%, 50% and 75% of its mean at
  200 Hz. Each is found by linear interpolation between neighbouring tested rates, then rounded to
  the nearest 10 Hz.

This spaces the levels by response, so every tap visibly changes the tongue. The earlier rule
("the first rate above 0") gave 30 Hz, where MN9 averages 0.2 Hz. Bitter uses the same levels.

Subcircuit rule (`pipeline/extract.py`): the union of neurons that spike at least once in golden
runs of the **full** brain over a listed set of build seeds. The runs cover the 5x5 level grid
plus level-switching scripts. The 42 input neurons are always included. As built, held-out set 1
(seeds 9000+) was folded into the build set once; the published membership figure comes from
held-out set 2 (seeds 9500+), which was never folded in (`results/subcircuit.json`).

Neuron index order: sugar GRNs 0-20 (in `SUGAR_GRN_IDS` order), bitter GRNs 21-41 (in
`BITTER_GRN_IDS` order), then every other neuron in the subcircuit in ascending FlyWire ID order.

```c
#define FLY_CONNECTOME_VERSION   "v630"
#define FLY_CONNECTOME_SHA256    "<sha256 of the canonical subcircuit, see codegen>"
#define FLY_N_NEURONS            <n>
#define FLY_N_CONNECTIONS        <m>
#define FLY_N_SUGAR              21
#define FLY_N_BITTER             21
#define FLY_N_INPUTS             (FLY_N_SUGAR + FLY_N_BITTER)
#define FLY_MN9                  <index of 720575940660219265>
#define FLY_DELAY_STEPS          18
#define FLY_A_M / FLY_A_S / FLY_C_VG / FLY_V_TH / FLY_W_SYN / FLY_W_POI   <int32 literals>
#define FLY_RASTER_ROWS          56
#define FLY_N_LEVELS             5
#define FLY_TONGUE_FULL_SCALE_HZ <golden mean MN9 rate at sugar 200 / bitter 0, rounded; UI only>

extern const uint32_t fly_row_ptr[FLY_N_NEURONS + 1];   /* CSR by presynaptic neuron */
extern const uint16_t fly_col[FLY_N_CONNECTIONS];       /* postsynaptic index, ascending per row */
extern const int16_t  fly_count[FLY_N_CONNECTIONS];     /* signed synapse count */
extern const uint8_t  fly_refractory_steps[FLY_N_NEURONS];
extern const uint64_t fly_flywire_id[FLY_N_NEURONS];
extern const uint16_t fly_raster_row[FLY_RASTER_ROWS];  /* neuron index shown on each raster row, top to bottom */
extern const uint16_t fly_level_hz[FLY_N_LEVELS];       /* taste levels the UI cycles through, [0] = 0 */
```

## 6. C API (`engine/src/fly_engine.h`)

The API is fixed by `engine/src/fly_engine.h` in this repo. The engine allocates no memory and
holds no global state; the caller owns the `fly_engine` struct.

## 7. Trace format

Both the host engine runner and the firmware trace mode print the same plain-text lines:

```
S <t> <i1> <i2> ...      a step with at least one spike, indices ascending
H <t> <crc32 8 hex>      after every 1000th step (t = 999, 1999, ...) and after the final step
```

The state hash is the IEEE CRC-32 (`zlib.crc32`) over `v[0..n-1]`, then `g[0..n-1]` as
little-endian int32, then `r[0..n-1]` as bytes, all taken after reset.

A stimulus script is JSON:
`{"seed": <uint32>, "steps": <int>, "events": [{"t": <int>, "sugar_hz": <int>, "bitter_hz": <int>}, ...]}`.
An event applies before step t. Rates are 0 until the first event.

## 7a. Validation layers

1. Golden and engine (host build): traces identical for every script in `tests/scripts/`.
2. Golden and engine (on the ESP32, through serial): traces identical.
3. Golden and Brian2: for each cell of the 5x5 sugar x bitter level grid, over 30 trials each, the
   difference in mean MN9 rate is expressed in combined standard errors, `|d| / sqrt(se1^2 + se2^2)`.
   If both SEs are 0, the means must be equal. Seeds are fixed before the run and never re-rolled.
   The pass threshold is **3.1 SE per cell**, a Bonferroni correction for 25 cells at a 5%
   family-wise rate. The 2 SE result is reported alongside it; at 2 SE a perfect model would be
   expected to fail about 1 of 25 cells by chance. Active-set Jaccard is reported too.
   Every value is written to `results/`, whether it passes or fails.
4. Subcircuit membership: the subcircuit is built from the build seeds (section 5), then the
   full-brain golden model is run on **held-out** seeds. On those seeds:
   - report the number of spikes per simulated second in neurons outside the subcircuit, with zero
     as the target;
   - check that subcircuit neurons spike identically in the full-brain run and in the subcircuit
     run for as long as no outside neuron has spiked.
