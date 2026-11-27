// Serial command mode at 115200 baud: bit-exactness trace and benchmark.
//
//   PING                            -> FTF 1 <connectome version> <sha256> N=<neurons>
//   RUN <seed> <steps> <n_events>   then n lines "E <t> <sugar_hz> <bitter_hz>"
//                                   -> SPEC section 7 trace lines (S and H), then DONE
//   BENCH                           -> steps/s and per-core load for silent, sugar, bitter, both; then DONE
//   LIVE <sugar> <bitter> <secs>    forces the live brain's levels; duty and dropped_ms every 5 s; then DONE
// Errors reply "ERR <reason>".
#ifndef FTF_TRACE_MODE_H
#define FTF_TRACE_MODE_H

// Call from loop(). Reads pending serial bytes; runs a command when a full line has arrived.
void trace_mode_poll();

#endif
