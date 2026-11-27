// Every pin and tuning constant in one place.
#ifndef FTF_CONFIG_H
#define FTF_CONFIG_H

#include <stdint.h>

// Pins (see WIRING.md).
constexpr int kPinSda = 21;
constexpr int kPinScl = 22;
constexpr int kPinSugarTouch = 32;   // T9
constexpr int kPinBitterTouch = 33;  // T8
constexpr int kPinBuzzer = 25;
constexpr int kPinBootButton = 0;

// OLED.
constexpr uint8_t kOledAddress = 0x3C;
constexpr int kOledWidth = 128;
constexpr int kOledHeight = 64;
constexpr uint32_t kI2cClockHz = 400000;
constexpr int kStatusLineHeight = 8;
constexpr int kPanelHeight = kOledHeight - kStatusLineHeight;  // 56: sprite and raster rows
constexpr int kPanelWidth = 64;                                // sprite left, raster right

// Brain task.
constexpr int kStepsPerMs = 10;                // dt = 0.1 ms
constexpr uint32_t kBrainSeed = 1;
constexpr uint32_t kMaxLagMs = 50;             // behind by more than this: drop the backlog and count it
constexpr uint32_t kDutyWindowUs = 250000;
constexpr float kRateTauMs = 100.0f;           // MN9 rate smoothing
constexpr int kBrainCore = 1;
constexpr int kBrainPriority = 3;              // above loopTask (1), below the kernel tasks
constexpr uint32_t kBrainStackBytes = 16384;
constexpr int kHelperCore = 0;                 // part 1 of every step; shares core 0 with the UI
constexpr int kHelperPriority = 4;             // above the brain and the UI: the brain core waits for it each step
constexpr uint32_t kHelperStackBytes = 6144;   // deliver_exact keeps a 2 KB sum array on the stack

// UI task.
constexpr uint32_t kFramePeriodMs = 40;        // 25 fps
constexpr int kUiCore = 0;
constexpr uint32_t kUiStackBytes = 4096;

// Tongue length is proportional to the smoothed MN9 rate: full length at kTongueFullScaleHz.
// PROVISIONAL: set to the MN9 rate at top sugar once results/ has it.
constexpr float kTongueFullScaleHz = 100.0f;

// Touch calibration: untouched samples at boot give baseline and noise; a touch is a drop of
// more than max(kTouchNoiseFactor x noise, baseline / kTouchFractionDivisor).
constexpr int kTouchWarmupReads = 8;
constexpr int kTouchCalibrationSamples = 64;
constexpr uint32_t kTouchNoiseFactor = 4;
constexpr uint32_t kTouchFractionDivisor = 10;

// Serial (trace and benchmark commands).
constexpr uint32_t kSerialBaud = 115200;
constexpr int kMaxScriptEvents = 128;
constexpr uint32_t kBenchmarkMs = 2000;

#endif
