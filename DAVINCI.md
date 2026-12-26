# Original da Vinci 1.0 • experimental Repetier 2.0 port

**Bench evaluation only. This project has never booted on the target controller.**
The base is [Repetier dev2 at 5f8bba8](https://github.com/repetier/Repetier-Firmware/tree/5f8bba857b0a17ed757063e2952897ef9dbed303).
The board assumptions come from the separate da Vinci Repetier 1.0.4 MODEL 0
profile. XYZprinting 1.2.7 is the installed factory firmware, with its own
version history. Neither the original printer nor the 1.0.4 project was changed.

## Scope

Select **davinci** explicitly. The default PlatformIO environment targets
another machine. The [profile](src/Repetier/src/davinci) is for a SAM3X8E
original 1.0 with a single extruder. It does not cover the 1.0A or other models.

- Cartesian motion uses the quintic velocity profile, 80/80/2560/99 steps per mm
  for X/Y/Z/E, a 200 mm cube print area and negative homing to active-high
  switches. The X and Y carriage limits include off-bed travel.
- Linear pressure advance defaults to zero. The upstream example's gain of
  177 was never calibrated on this machine. It is independent of the 177 °C
  cold extrusion limit. M900 remains available for deliberate tuning.
- Native USB, a 20×4 parallel LCD, six active-low keys, a beeper, the hotend
  cooler, bed and extruder heaters, and software SPI for the SD socket are
  configured. Right acts as OK. Home returns to the top menu.
- The build copies the Arduino Due variant into its own output directory.
  Local indexes 92–99 represent PB3–PB9 and PB24. The installed core stays
  unchanged. M42 GPIO writes are disabled on this controller.
- The profile does not use a part cooling fan, automatic probing or leveling,
  the door switch, case light, filament sensing or cartridge electronics.
  Do not rely on a door interlock. PID values, sensor tables and motion limits
  need independent hardware verification.

## Build and test without a printer

Run these commands from the source root with Git, Python 3.10+ and uv.
Initial dependency installation needs network access. The platform tag
resolved to commit `330672263494d47bace30cb96272b568fbd790ce` in this build.

```sh
work=$(mktemp -d "$HOME/davinci-v2-check.XXXXXXXX")
export PLATFORMIO_CORE_DIR="$work/pio"
export PLATFORMIO_BUILD_DIR="$work/build"
export PLATFORMIO_LIBDEPS_DIR="$work/deps"
uvx --from platformio==6.2.0 pio pkg install --global --platform 'https://github.com/platformio/platform-atmelsam.git#v6.0.1'
(cd src/Repetier && uvx --from platformio==6.2.0 pio run -e davinci -j 4)
uv run tests/davinci.py "$PLATFORMIO_BUILD_DIR/davinci/firmware.elf" -v
```

The toolchain used Arduino SAM 1.6.12, GCC ARM 7.2.1, CMSIS 1.40500.0 and
CMSIS Atmel 1.2.2. The Arduino Wire library emits initialization-order
warnings. The [test suite](tests/davinci.py) runs the linked ARM code in
Unicorn with simulated peripherals, a synthetic FAT16 card and injected
faults. It relies on symbols and field offsets in this particular build.
Changing the ABI or profile requires checking those offsets again.

The tests exercise C++ initialization and printer setup, individual axis
pulses, coordinated X/E motion, homing failure shutdown, parking and pause
isolation, key handling, warning text, temperature conversion, heater faults
(including stalls below target and wait timeouts), PID autotuning, fan
commands, USB serial long comments, SD job state transitions and uploads,
the SD-to-serial handoff and calibration storage across M-codes, LCD menus
and M500/M501/M502. Clock checks compare instruction counts. They cannot
establish electrical timing, USB enumeration, interrupt latency, watchdog
operation or physical print quality. The tests simulate failed writes and
closes. The FAT16 read test uses the linked filesystem code.

On 26 December 2026 (NZDT), two clean builds of the code at `48a7ba3`
produced identical binaries. All 85 ARM tests passed.

## Settings and faults

Use a dedicated test card. Settings are stored as a 4096-byte record at
`/davinci2.bin`. **This build uses settings tag 22.** It rejects records
from the earlier tag 21 experiment to avoid silently restoring the previous
pressure advance. On rejection the firmware uses compiled defaults and
leaves the original file in place. Keep a copy before using M500 or LCD Save,
which can overwrite that file. Recheck calibration before reusing settings.

The loader checks the layout, checksum and motion and heater parameters
at startup. It verifies homing backoff, park coordinates, tool limits,
filament diameter and retraction settings. Live commands (M92, M200–M204,
M207, M218, M900) and LCD extruder/PID editors enforce the same ranges, and
single-tool XYZ offset menus are hidden. This single-tool profile assumes
zero tool offsets and an identity leveling matrix. Travel calculations use
that matrix even when leveling is disabled. M206 validates edits against
pending changes, including updated travel limits. M502 restores active tool
settings and reattaches the extruder motor. Failed M500 saves leave the RAM
settings mirror intact so M501 reloads the last valid record. Later card
insertion does not change live calibration.

M500 or LCD Save explicitly enables writes to a new card. A failed save is
reported and retried after 15 seconds while the same card remains mounted.
Power loss during replacement can leave a partial file. The checksum detects
some damage and provides no authentication.

The USB serial emergency parser discards comment body bytes before they can
fill the 128-byte prefetch buffer, preventing long slicer comments from
stalling subsequent commands. The SD parser accepts a final ASCII line
without a newline and clears comment state before changing sources. The
parser aborts the job on an overlong command (more than 95 bytes of ASCII
command text), an incomplete binary record, a failed checksum or an
unrecoverable read or seek error. SD file uploads (M28/M29) check write,
sync, close and receive-timeout errors before reporting completion. Card
loss during a job cancels it and invalidates homing. Failed homing halts
immediately without marking the axis homed or commanding an extra Z lift,
and SD pause/resume tracks its saved position separately from the M401/M402
stack. A normal end of file still relies on explicit shutdown commands in
the job.

A bad temperature sample removes heater demand.
The hotend fan is requested during heating and on sensor failure. The
hotend and bed have separate no-rise timeout limits of 20 and 300 seconds,
enforced both during warmup (until within 2 °C of target) and if a holding
heater stalls more than 2 °C below target. Optional max-wait limits compare
elapsed time cleanly across timer rollover. M303 starts only below its
target, checks for at least a 1 °C rise per timeout window (restarting on
each heating phase), checks that temperature falls if cooling still uses
nonzero PWM, and refreshes derived PID gains when storing results. A
stalled powered phase, sensor loss or excessive temperature trips a fatal
stop. Normal cancellation removes heater demand without creating a fault.
Resolve the cause before using M999. The reset does not request heat.

These are software checks. They cannot detect every wiring or sensor failure.

## Before considering use on the original machine

1. Verify the board revision and pin assignments against a matching spare.
   Prove a stock recovery and cold boot on that spare. The archived stock
   1.2.6 candidate has never been demonstrated to restore this controller.
2. With heaters and motors physically disconnected, validate the outputs
   on reset, native USB, LCD, keys, individual switch states, sensor values
   against independent measurements, and sensor fault responses. The Due USB
   driver can trigger bootloader mode on a 1200-baud port close.
3. Measure SD clock and step waveforms. Check blank and populated cards,
   removal during operations and persistence after a power cycle. Check the
   250 kHz identification and 4 MHz transfer ceilings with actual hardware.
4. Validate direction, travel bounds, endstop stopping and thermal protection
   under controlled bench conditions before any live print. Simulated motion
   cannot verify the mechanical path or the heater power electronics.
