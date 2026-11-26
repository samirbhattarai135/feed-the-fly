# feed-the-fly

A handheld ESP32 that runs a real piece of fruit-fly brain. About 550 neurons of the sugar and bitter
taste-to-feeding circuit, wired exactly as the FlyWire connectome maps them, are simulated in real time
in fixed point. Touch the sugar pad and the fly on the OLED sticks out its tongue; add bitter and it stops.

Status: under construction. No numbers in this README are final until they appear in `results/`.

## Layout

| Path | What |
|---|---|
| `docs/SPEC.md` | the neuron arithmetic, shared by the Python golden model and the C engine |
| `pipeline/` | Python: data fetch, Brian2 baseline, golden model, subcircuit extraction, code generation |
| `engine/` | plain C11 engine, laid out as an Arduino library |
| `firmware/feed_the_fly/` | ESP32 sketch: touch, OLED, buzzer, tasks |
| `tests/` | host differential tests and the subcircuit membership check |
| `results/` | every number this project quotes, one JSON file per milestone |

## Setup

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pipeline.connectome      # downloads the data and checks SHA-256
```

## Data and credit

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
