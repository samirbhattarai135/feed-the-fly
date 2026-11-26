"""Run a stimulus script on the ESP32 and write its SPEC section 7 trace to a file.

    python tools/capture_trace.py tests/scripts/foo.json --port /dev/cu.usbserial-0001 --out device_foo.txt

The output has only the S and H lines, so it can be diffed against the golden trace directly.
"""
import argparse
import json
import sys
import time

import serial

BAUD = 921600
HANDSHAKE_SECONDS = 15  # opening the port resets the board; it needs time to boot
LINE_TIMEOUT_SECONDS = 60  # longest silence tolerated mid-trace


def read_line(port: serial.Serial) -> str:
    raw = port.readline()
    return raw.decode("ascii", errors="replace").strip()


def handshake(port: serial.Serial) -> str:
    deadline = time.monotonic() + HANDSHAKE_SECONDS
    while time.monotonic() < deadline:
        port.write(b"PING\n")
        for _ in range(8):
            line = read_line(port)
            if line.startswith("FTF "):
                return line
    raise TimeoutError("no FTF banner from the board; is the firmware flashed and the port right?")


def send_script(port: serial.Serial, script: dict) -> None:
    events = script["events"]
    lines = [f"RUN {script['seed']} {script['steps']} {len(events)}"]
    lines += [f"E {e['t']} {e['sugar_hz']} {e['bitter_hz']}" for e in events]
    port.write(("\n".join(lines) + "\n").encode("ascii"))


def capture(port: serial.Serial, out) -> int:
    count = 0
    last_data = time.monotonic()
    while True:
        line = read_line(port)
        if not line:
            if time.monotonic() - last_data > LINE_TIMEOUT_SECONDS:
                raise TimeoutError("board went silent before DONE; trace is truncated")
            continue
        last_data = time.monotonic()
        if line == "DONE":
            return count
        if line.startswith("ERR"):
            raise RuntimeError(f"board reported: {line}")
        if line[0] in "SH":
            out.write(line + "\n")
            count += 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("script", help="stimulus script JSON (SPEC section 7)")
    parser.add_argument("--port", required=True, help="serial port, e.g. /dev/cu.usbserial-0001")
    parser.add_argument("--out", required=True, help="trace file to write")
    parser.add_argument("--baud", type=int, default=BAUD)
    args = parser.parse_args()

    with open(args.script) as f:
        script = json.load(f)

    with serial.Serial(args.port, args.baud, timeout=0.5) as port:
        banner = handshake(port)
        print(banner, file=sys.stderr)
        port.reset_input_buffer()
        send_script(port, script)
        with open(args.out, "w") as out:
            lines = capture(port, out)
    print(f"wrote {lines} trace lines to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
