# XYZprinting da Vinci 1.0 (Repetier-Firmware 2.0) — Complete User & Slicer Guide

This is a standalone operating guide for an **XYZprinting da Vinci 1.0 (`3DP01P`, Gen-1 `3DP03-ES021` ATSAM3X8E motherboard)** running the custom **Repetier-Firmware 2.0 (`davinci` profile)** from this repository.

> [!IMPORTANT]
> **Scope:** This guide applies specifically to the original single-extruder **da Vinci 1.0** (`3DP01P`, ATSAM3X8E) flashed with this repository's `davinci` environment. It does **not** apply to the da Vinci 1.0A, 1.0 Pro, 2.0 Duo, Jr., or Mini.

---

## 1. What Changed Compared to Stock Firmware

Replacing XYZprinting's factory firmware with Repetier 2.0 turns the da Vinci 1.0 into a standard, open G-code 3D printer:

| Feature | Stock XYZprinting Firmware | This Repetier 2.0 Firmware |
| :--- | :--- | :--- |
| **Filament cartridges** | Proprietary DRM chip required | **Any 1.75 mm filament** (no chip needed) |
| **File format** | Encrypted `.3w` via XYZware | **Standard plain-text G-code** (`.gcode`, `.gco`, `.gc`, `.g`, `.nc`) |
| **Slicers** | XYZware only | **OrcaSlicer, PrusaSlicer, Cura, SuperSlicer, IdeaMaker, Simplify3D, Kiri:Moto, Slic3r, etc.** |
| **Host control** | Proprietary USB protocol | **Standard USB serial (`115200` baud)** — OctoPrint, Repetier-Host, Repetier-Server, Pronterface |
| **Motion planner** | Stock XYZ planner | Repetier 2.0 **quintic velocity profile** (`VELOCITY_PROFILE 2`), optional linear advance (`M900`) & arcs (`G2`/`G3`) |
| **Settings storage** | Factory EEPROM | 4096-byte validated file on internal microSD at `/davinci2.bin` (tag `23`) |

### Hardware Features Intentionally Disabled in This Profile

Keep these differences in mind for safe operation (defined in [`src/Repetier/src/davinci/Configuration.h`](../src/Repetier/src/davinci/Configuration.h)):

- **No door or top-lid safety interlock** (`DOOR_PIN -1`): The printer will **not** pause or shut down if you open the front door or top lid while moving or heating. Keep hands and tools clear during operation.
- **No part-cooling fan** (`NUM_FANS 0`): The original da Vinci 1.0 has only a **hotend heatsink cooling fan** (controlled automatically at ≥ 50 °C), not a nozzle/part-cooling blower. `M106`/`M107` commands are safely ignored.
- **No automatic bed probing/leveling** (`Z_PROBE_TYPE_NONE`, `LEVELING_METHOD 0`): The stock 3-pad electrical contact probe is unused. Level the glass bed manually using the three thumbscrews under the bed.
- **No filament runout sensor, cartridge reader, or case light control.**

---

## 2. Critical Safety & USB Warnings

> [!CAUTION]
> **NEVER open or close the USB serial port at `1200` baud!**
> Because the da Vinci 1.0 runs on an Arduino Due–compatible ATSAM3X8E native USB stack (`src/Repetier/src/boards/due/usb/usb_task.c`), opening and closing `/dev/ttyACM0` (or `COMx` on Windows) at **1200 baud** triggers a **chip erase and drops the board into SAM-BA bootloader mode (`03eb:6124`)**.
>
> - Always configure host software, slicers, and terminals explicitly to **`115200` baud**.
> - **Disable "Auto-detect baud rate"** in OctoPrint / Pronterface / Cura if it probes `1200` baud.
> - On Linux, ensure **ModemManager** does not probe `/dev/ttyACM*` (or add a udev rule with `ENV{ID_MM_DEVICE_IGNORE}="1"` for VID `03eb`, PID `2424`).
> - In Repetier-Host, set **Reset on Connect** to **Disabled**.

> [!WARNING]
> **Thermal & Mechanical Safety**
> - Never leave the printer unattended, especially during initial prints or PID tuning.
> - The glass bed can reach **130 °C** and the hotend **270 °C** (stay at or below **250 °C** continuously on the stock PTFE-lined hotend).
> - Always ensure your slicer's **End G-code** explicitly sends `M104 S0` and `M140 S0` — normal end-of-file relies on explicit shutdown commands.

---

## 3. Machine Specifications Reference

Values below match [`src/Repetier/src/davinci/Configuration.h`](../src/Repetier/src/davinci/Configuration.h), [`src/Repetier/src/davinci/Configuration_io.h`](../src/Repetier/src/davinci/Configuration_io.h), and [`src/Repetier/src/davinci/pins.h`](../src/Repetier/src/davinci/pins.h):

| Parameter | Value | Notes |
| :--- | :--- | :--- |
| **Kinematics** | Cartesian | Moving Z bed; X/Y gantry at top |
| **Printable Area (Bed)** | **200 × 200 × 200 mm** | `X: 0..200`, `Y: 0..200`, `Z: 0..200` |
| **Full Carriage Travel** | `X: -33..204`, `Y: -12..205`, `Z: 0..200` | Off-bed travel reaches back-right home & drip tray |
| **Home Position (`G28`)** | `X = -33`, `Y = -12`, `Z = 0` | Back-right corner; bed at top (`Z_HOME_DIR -1`) |
| **Endstops** | Optical, active-high (`x_min`, `y_min`, `z_min`) | Homing required before normal moves (`MOVE_*_WHEN_HOMED 1`) |
| **Park Position** | `X = 0`, `Y = 200`, `Z +5 mm` (Z moves first) | Moves carriage out of the way |
| **Nozzle Diameter** | **0.4 mm** | Stock da Vinci 1.0 hotend |
| **Filament Diameter** | **1.75 mm** | Direct-drive extruder |
| **Steps / mm** | `X: 80`, `Y: 80`, `Z: 2560`, `E: 99` | Validated ±20% range via `M92` |
| **Max Feedrates** | `X/Y: 200 mm/s`, `Z: 5 mm/s`, `E: 50 mm/s` | Homing speeds: `X/Y: 40 mm/s`, `Z: 3 mm/s` |
| **Max Accelerations** | `X/Y: 1000 mm/s²`, `Z: 100` (travel `150`), `E: 5000 mm/s²` | `MAX_JERK 10`, `MAX_ZJERK 0.3` |
| **Hotend Heater (`P0`)** | Max **270 °C**, cold-extrude lockout **< 177 °C** | 1 s PID period; **20 s** decoupling timeout |
| **Heated Bed (`P1`)** | Max **130 °C** | 1 s PID period; **300 s** decoupling timeout |
| **Hotend Heatsink Fan** | Automatic (`PD0`) | Turns ON at **≥ 50 °C** and during sensor faults |
| **USB Interface** | Native USB CDC (`03eb:2424`) | **115200 baud**, 8N1 (Linux: `/dev/ttyACM0`) |
| **Internal SD Card** | Software SPI microSD (FAT16 / FAT32) | Settings stored at `/davinci2.bin` (tag `23`) |
| **SD Line Length Limit** | **95 ASCII bytes max** (`MAX_CMD_SIZE 96`) | Longer SD lines abort the job — disable thumbnails! |

---

## 4. Front Panel LCD & 6-Key Controls

The printer uses a **16×4 Winstar WH1604A** character display and six front-panel buttons (`src/Repetier/src/controller/gui.cpp` and [`Configuration_io.h`](../src/Repetier/src/davinci/Configuration_io.h)):

### Status Screen Layout
```text
E: 24/Off Z???.?   <- Hotend current/target (°C) and Z height (???.? until homed)
B: 24/Off FR100%   <- Bed current/target (°C) and Feedrate multiplier (%)
M:off Flow:100%    <- Stepper motors state (M:off / M:on) and Flow multiplier (%)
Ready              <- Printer status, messages, or fault alerts
```

### Front-Panel Button Mapping
- **OK** or **Right (`>`)**: Enter menu / confirm selection (`ControllerClick` / `ControllerRight`)
- **Left (`<`)**: Go back one menu level (`ControllerBack`)
- **Up (`^`) / Down (`v`)**: Scroll menu items or adjust numeric values (`ControllerPrevious` / `ControllerNext`)
- **Home**: Return immediately to the main status screen (`ControllerHome`)

> [!TIP]
> The LCD automatically returns to the main status screen after 30 seconds of inactivity (`UI_AUTORETURN_TO_MENU_AFTER 30000`).

---

## 5. First-Time Bring-Up & Calibration Checklist

Complete these steps **once** after flashing before running your first full print:

### Step 1: Verify Endstops & Axis Directions
Connect over USB at **115200 baud** (using Pronterface, Repetier-Host, OctoPrint terminal, or a Python script):

1. Check endstop status with `M119`. With all axes clear of their optical sensors, it should report:
   ```text
   endstops hit: x_min:L  y_min:L  z_min:L
   ```
   Blocking each optical sensor with an opaque card/metal tab should flip the corresponding axis to `H` (note: thin white paper can pass infrared light).
2. Because `MOVE_X/Y/Z_WHEN_HOMED` is enabled, unhomed moves are ignored unless destination checking is temporarily turned off (`G1 P0`). To test motor direction gently from the center of travel:
   ```gcode
   G91
   G1 P0
   G1 Z10 F180    ; Glass bed should move DOWN ~10 mm
   G1 X10 F1200   ; Print head should move LEFT ~10 mm (away from right home)
   G1 Y10 F1200   ; Y gantry should move FORWARD ~10 mm (away from rear home)
   G1 P1
   G90
   ```
3. With your hand near the main power switch, test homing one axis at a time, then all together:
   ```gcode
   G28 X
   G28 Y
   G28 Z
   ```
   - `G28 X` moves the head to the **right** (`X = -33`).
   - `G28 Y` moves the gantry to the **back** (`Y = -12`).
   - `G28 Z` raises the glass bed to the **top** (`Z = 0`).

### Step 2: Manual 3-Point Bed Leveling
1. Heat the bed to your normal printing temperature (e.g., `M140 S60` for PLA or `M140 S95` for ABS) and wait 5 minutes for the glass to expand evenly.
2. Home all axes (`G28`).
3. Move to the three leveling points just above the bed (raising Z by 5 mm before each XY move so the nozzle never scrapes):
   - **Front-left:** `G1 Z5 F180` → `G1 X20 Y180 F3000` → `G1 Z0.1 F180`
   - **Front-right:** `G1 Z5 F180` → `G1 X180 Y180 F3000` → `G1 Z0.1 F180`
   - **Rear-center:** `G1 Z5 F180` → `G1 X100 Y20 F3000` → `G1 Z0.1 F180`
4. Slide a standard piece of printer paper (~0.1 mm) between the nozzle and glass at each point. Turn the thumbscrew under that corner until you feel light, even drag on the paper.
5. Repeat the loop once more (adjusting one thumbscrew slightly tilts the other corners).

### Step 3: PID Autotuning & Saving Settings
The compiled PID values are conservative starting points (`P=14, I=0.6, D=24` for hotend; `P=40, I=1.0, D=50` for bed). Tune them for your specific heaters with `M303`:

- **Hotend (`P0`)** — tune near your typical print temp (e.g., 200 °C for PLA or 235 °C for ABS):
  ```gcode
  M303 P0 S200 R8 X
  ```
  *(Confirm the hotend heatsink fan turns on automatically once temperature crosses 50 °C.)*
- **Heated Bed (`P1`)** — tune near your typical bed temp (e.g., 60 °C for PLA or 95 °C for ABS):
  ```gcode
  M303 P1 S60 R5 X
  ```
  *(Parameters in Repetier 2.0: `P0`=hotend, `P1`=bed, `S`=target °C, `R`=cycles 5–20, `C`=method 0–4, `X`=store result in RAM.)*
- **Save permanently to SD card (`/davinci2.bin`):**
  ```gcode
  M500
  ```
  > [!NOTE]
  > Make sure a dedicated or backed-up microSD card is inserted before running `M500`. `M500` writes `/davinci2.bin` without touching stock XYZprinting files.

### Step 4: Load Filament & Optional Calibration
1. Heat the hotend above the **177 °C** cold-extrusion lockout (e.g., `M109 S205` for PLA, `M109 S235` for ABS).
2. Feed 1.75 mm filament down the top guide tube into the extruder and extrude 30–50 mm slowly (`G91`, `G1 E40 F180`, `G90`) until clean filament flows from the nozzle.
3. *(Optional) E-steps check:* Mark filament 120 mm above the extruder entry, extrude 100 mm (`G91`, `G1 E100 F120`, `G90`), measure remaining distance `rem`, compute `new_steps = 99 * 100 / (120 - rem)`, and apply with `M92 E<new_steps>` followed by `M500`. (Note: [`settings.cpp`](../src/Repetier/src/davinci/settings.cpp) clamps `E` steps/mm to `79.2..118.8`.)
4. *(Optional) Linear Pressure Advance:* Defaults to `0` (disabled). If desired, calibrate with a pressure-advance test pattern and set via `M900 K<value>` (`0..1000`; internally scaled by `0.001`), then save with `M500`.

---

## 6. Creating 3D Models (CAD & Model Sources)

The printing workflow is always: **3D Model (`.stl` / `.3mf` / `.obj`) → Slicer (`.gcode`) → Printer (USB or SD card)**.

### Ready-to-Print Model Libraries
Download `.stl` or `.3mf` files directly from:
- **Printables** (`printables.com`) — high-quality models, mechanical parts, and calibration prints.
- **Thingiverse** (`thingiverse.com`) — huge library including legacy da Vinci 1.0 mods and upgrades.
- **MakerWorld** (`makerworld.com`) — modern community models (export STL/3MF if a `.3mf` contains Bambu-only profiles).
- **Thangs** (`thangs.com`) & **Cults3D** (`cults3d.com`) — broad search across repositories.

### CAD & 3D Modeling Tools (Design Your Own Parts)
| Tool | Best For | Platform / Cost |
| :--- | :--- | :--- |
| **Tinkercad** | Absolute beginners, quick brackets & signs | Web browser / Free |
| **Onshape** | Parametric mechanical CAD without local install | Web browser / Free (public docs) |
| **FreeCAD** | Open-source parametric CAD (fully offline) | Linux, macOS, Windows / Free |
| **Autodesk Fusion** | Engineering & mechanical assemblies | Windows, macOS / Free personal tier |
| **OpenSCAD** | Programmatic / code-driven parametric parts | Linux, macOS, Windows / Free |
| **Blender** | Figurines, organic sculpting, artistic meshes | Linux, macOS, Windows / Free |

> [!TIP]
> Export designs as **`.stl`** (binary STL, millimeter units) or **`.3mf`**. If a mesh has non-manifold holes, OrcaSlicer, PrusaSlicer, and MeshLab can auto-repair it before slicing.

---

## 7. Slicers & G-code Generation Tools

Because this firmware accepts standard Repetier G-code, you can use virtually any modern slicer.

### Mandatory Settings for EVERY Slicer on This Printer

Before reviewing individual slicers, make sure these six rules are applied in **whichever slicer you pick**:

1. **G-code Flavor:** Choose **`Repetier`** (if unavailable, `Marlin (legacy)` is the closest fallback).
2. **Build Volume & Origin:** `200 × 200 × 200 mm`, origin at **front-left `(0, 0)`**, rectangular bed.
3. **Nozzle & Filament:** **0.4 mm** nozzle, **1.75 mm** filament, **direct-drive** retraction (**1.0–2.0 mm** at **30–40 mm/s** — never Bowden 5–6 mm!).
4. **Disable G-code Thumbnails & Verbose Metadata Blocks (CRITICAL for SD printing):**
   The SD card parser enforces a **95-byte ASCII command line limit** (`MAX_CMD_SIZE 96` in [`src/Repetier/src/communication/gcode.h`](../src/Repetier/src/communication/gcode.h)). Embedded PNG/QOI/JPG base64 thumbnails or huge comment lines can exceed limits or bloat files unnecessarily. Turn off `G-code thumbnails` and keep custom G-code lines short.
5. **Part-Cooling Fan:** The stock da Vinci 1.0 has **no part-cooling fan** (`NUM_FANS 0`). Set fan speed to 0% (or leave defaults — `M106`/`M107` are ignored harmlessly) and compensate for PLA by keeping the door/lid open and setting a minimum layer time of **15–20 s**.
6. **File Extension:** Save output as **`.gcode`** (firmware also accepts `.gco`, `.gc`, `.g`, `.nc`).

---

### Recommended Slicers Compared

#### 1. OrcaSlicer *(Recommended Overall)*
- **Platforms:** Linux, macOS, Windows (Free, open-source).
- **Why use it:** Modern PrusaSlicer/Bambu-derived engine with built-in calibration generators (temperature tower, flow rate, retraction, pressure advance), tree/organic supports, scarf seams, and direct upload to OctoPrint / Repetier-Server.
- **How to configure:**
  1. Add a **Custom / Generic FFF Printer** (e.g., *MyKlipper* or *Generic Marlin/Repetier* template → edit machine settings).
  2. **Machine G-code → G-code flavor:** **`Repetier`**.
  3. **Printable area:** `200 × 200 mm`, **Max print height:** `200 mm`, **Origin:** `(0, 0)`.
  4. **Extruder:** Nozzle `0.4 mm`, Filament `1.75 mm`, Retraction length `1.5 mm`, Retraction speed `35 mm/s`.
  5. **Motion Limits:** Max speed X/Y `200`, Z `5`, E `50`; Max accel X/Y `1000`, Z `100`, E `5000`; Jerk X/Y `10`, Z `0.3`.
  6. **Basic Information → G-code thumbnails:** Leave **blank / disabled** for SD card compatibility.
  7. Paste the **Start / End G-code** from Section 8 below.

#### 2. PrusaSlicer *(Rock-Solid & Native Repetier Support)*
- **Platforms:** Linux, macOS, Windows (Free, open-source).
- **Why use it:** First-class native **`Repetier`** G-code flavor, reliable slicing, organic supports, variable layer height, and direct OctoPrint / Repetier-Server push.
- **How to configure:**
  1. **Configuration Wizard → Custom Printer → Define a custom printer profile**.
  2. **Firmware type:** **`Repetier`**.
  3. **Bed shape:** Rectangular `200 × 200 mm`, Origin `0, 0`; **Max print height:** `200 mm`.
  4. **Nozzle:** `0.4 mm`; **Filament:** `1.75 mm`.
  5. Under **Printer Settings → General**, leave **G-code thumbnails** empty.
  6. Under **Printer Settings → Extruder 1**, set Retraction Length `1.5 mm`, Retraction Speed `35 mm/s`.
  7. Paste the **Start / End G-code** from Section 8.

#### 3. UltiMaker Cura *(Best for Beginners)*
- **Platforms:** Linux, macOS, Windows (Free, open-source).
- **Why use it:** Approachable UI, huge marketplace of plugins (Calibration Shapes, OctoPrint Connection, Auto Orientation), and native **`Repetier`** flavor.
- **How to configure:**
  1. **Preferences → Printers → Add → Add a non-networked printer → Custom → Custom FFF printer**.
  2. **Printer tab:** X `200 mm`, Y `200 mm`, Z `200 mm`, Rectangular, Heated bed **checked**, Origin at center **unchecked**, **G-code flavor:** **`Repetier`**.
  3. **Extruder 1 tab:** Nozzle `0.4 mm`, Compatible material diameter **`1.75 mm`** *(important: Cura defaults custom printers to 2.85 mm — you MUST change this to 1.75 mm!)*.
  4. Paste the **Cura Start / End G-code** from Section 8.

#### 4. SuperSlicer *(Power Users)*
- **Platforms:** Linux, macOS, Windows (Free, open-source).
- **Why use it:** PrusaSlicer fork exposing extra calibration and extrusion width/flow controls; supports **`Repetier`** G-code flavor identically to PrusaSlicer.

#### 5. IdeaMaker (Raise3D)
- **Platforms:** Linux, macOS, Windows (Free).
- **Why use it:** Excellent surface finish, texture painting, and customizable manual support pillars. Configure as a custom `200 × 200 × 200 mm` single-extruder printer with `1.75 mm` filament and `Repetier` / `Marlin` G-code, disabling embedded preview images if printing from SD.

#### 6. Simplify3D
- **Platforms:** Linux, macOS, Windows (Paid).
- **Why use it:** Fast slicer with manual supports and multi-process printing. Start from a `200 × 200 × 200 mm` Cartesian profile, set **Firmware Type** to **Repetier**, `1.75 mm` filament, and paste the Start/End G-code below.

#### 7. Kiri:Moto *(No-Install Browser Slicer)*
- **Platforms:** Any web browser (`grid.space/kiri/`, Free, open-source).
- **Why use it:** Runs 100% locally in the browser (works on Chromebooks or locked-down machines). Choose **Mode → FDM**, create a custom `200 × 200 × 200 mm` device with `0.4 mm` nozzle, `1.75 mm` filament, origin corner, and standard Repetier Start/End G-code.

#### 8. Slic3r (Classic)
- **Platforms:** Linux, macOS, Windows (Free, open-source).
- **Why use it:** Bundles directly inside **Repetier-Host** for an all-in-one slice-and-print workflow.

#### 9. Specialized G-code & Creative Tools
- **HueForge** — Multi-color filament painting using layer-height color swaps (pause via LCD or `M25`/`M600` workflow).
- **ItsLitho / 3DP Rocks** — Convert photos into 3D-printable lithophane `.stl` files, then slice in OrcaSlicer/PrusaSlicer/Cura.
- **FullControl GCode Designer** (Python) — Generate experimental non-planar, mathematical, or vase-mode G-code directly (just stay within `X/Y/Z 0..200`, `MAX_FEEDRATE_Z 5 mm/s`, and < 95 chars per line).

#### What NOT to Use
- **XYZware / XYZprint:** Generates encrypted `.3w` files tied to stock XYZprinting firmware. They will **not** run on Repetier 2.0.

---

## 8. Copy-Paste Start & End G-code

All lines below are deliberately short (< 60 bytes) for 100% SD card and USB compatibility, heat safely while parked off-bed (`X=-33, Y=-12`), clear the bed edge at `Z=5` before travelling onto the glass, and explicitly turn off heaters at the end of the job.

### PrusaSlicer / OrcaSlicer / SuperSlicer

**Start G-code:**
```gcode
G21 ; mm units
G90 ; absolute positioning
M82 ; absolute extrusion
M140 S[first_layer_bed_temperature] ; start bed heating
M104 S150 ; preheat nozzle without oozing
G28 ; home X/Y/Z (parks off-bed at back-right)
M190 S[first_layer_bed_temperature] ; wait for bed
M109 S[first_layer_temperature] ; wait for nozzle
G1 Z5 F180 ; clear bed edge
G1 X5 Y5 F3000 ; move to front-left corner
G1 Z0.3 F180 ; drop to prime height
G92 E0
G1 Y105 E12 F900 ; purge line
G1 X6 F3000
G1 Y5 E24 F900 ; second pass
G92 E0
G1 Z2 F180
```

**End G-code:**
```gcode
M104 S0 ; turn off hotend
M140 S0 ; turn off bed
G91 ; relative positioning
G1 E-2 F1800 ; small retract
G1 Z5 F180 ; lower bed 5 mm away from nozzle
G90 ; absolute positioning
G1 X0 Y200 F3000 ; park carriage
M84 ; disable steppers
```

### UltiMaker Cura

**Start G-code:**
```gcode
G21 ; mm units
G90 ; absolute positioning
M82 ; absolute extrusion
M140 S{material_bed_temperature_layer_0}
M104 S150
G28
M190 S{material_bed_temperature_layer_0}
M109 S{material_print_temperature_layer_0}
G1 Z5 F180
G1 X5 Y5 F3000
G1 Z0.3 F180
G92 E0
G1 Y105 E12 F900
G1 X6 F3000
G1 Y5 E24 F900
G92 E0
G1 Z2 F180
```

**End G-code:**
```gcode
M104 S0
M140 S0
G91
G1 E-2 F1800
G1 Z5 F180
G90
G1 X0 Y200 F3000
M84
```

---

## 9. Recommended Material Profiles for the da Vinci 1.0

| Setting | ABS *(Native Strength)* | PLA *(Needs Extra Airflow)* | PETG |
| :--- | :--- | :--- | :--- |
| **Nozzle Temp** | 230–245 °C | 195–210 °C | 230–245 °C |
| **Bed Temp** | 90–105 °C | 50–60 °C | 70–80 °C |
| **Enclosure Door & Lid** | **Closed** (prevents warping) | **Wide Open** (no part fan!) | **Cracked / Open** |
| **Print Speed** | 40–60 mm/s | 35–50 mm/s | 35–50 mm/s |
| **First Layer Speed** | 20 mm/s | 20 mm/s | 20 mm/s |
| **Layer Height** | 0.20 mm (0.12–0.28 mm) | 0.20 mm (0.12–0.28 mm) | 0.20 mm |
| **Retraction** | 1.5–2.0 mm @ 35–40 mm/s | 1.0–1.5 mm @ 35–40 mm/s | 1.5–2.0 mm @ 30–35 mm/s |
| **Glass Bed Prep** | PVA glue stick, Kapton, or ABS slurry | PVA glue stick or blue painter's tape | **Always use glue stick or tape** (raw PETG can chip bare glass!) |
| **Special Notes** | Ventilate room (ABS fumes) | Set min layer time ≥ 15–20 s; optional small desk fan pointed through front door for overhangs | Avoid over-squishing first layer |

> [!TIP]
> **Printing PLA without a part-cooling fan:** Because the da Vinci 1.0 lacks a nozzle fan, small spires and steep overhangs can stay soft on PLA. Print at the lower end of the filament's temperature range (195–200 °C), leave the door and top lid open, increase minimum layer time to 15–20 seconds (or print two copies side-by-side so each layer cools), and orient overhangs toward the open door.

---

## 10. Ways to Send & Run Prints

You have two primary ways to print: **over USB** or **from the internal microSD card**.

### Method A: Print Over USB (Host Software)

Connect a USB-B cable from the back of the printer to a computer or Raspberry Pi. The printer enumerates as **`03eb:2424`** (`/dev/ttyACM0` on Linux, `COMx` on Windows, `/dev/cu.usbmodem*` on macOS).

> Remember: **ALWAYS select `115200` baud** (never `1200` baud, never auto-baud!).

| Host Tool | Best For | Key Setup Notes |
| :--- | :--- | :--- |
| **OctoPrint** | Dedicated Raspberry Pi / Linux server; browser UI, webcam, slicer direct-send | Set Serial Port to `/dev/ttyACM0` and Baudrate explicitly to **`115200`**. Connect OrcaSlicer/PrusaSlicer/Cura directly via API key. |
| **Repetier-Host** | All-in-one desktop control + slicing + EEPROM editor | Printer Settings → Connection: Port `/dev/ttyACM0` (or `COMx`), Baud **`115200`**, Transfer Protocol `Autodetect` or `ASCII`, **Reset on Connect: Disabled**. |
| **Repetier-Server** | Multi-printer headless web server | Native Repetier 2.0 support; set firmware to `Repetier`, baud `115200`. |
| **Pronterface (Printrun)** | Lightweight calibration, terminal commands, quick bench tests | Select port and **`115200`** baud before clicking Connect. |

*(Note: Mainsail and Fluidd are web interfaces for Klipper firmware and do not talk directly to Repetier firmware — use OctoPrint or Repetier-Server instead.)*

### Method B: Print from the Internal MicroSD Card (Untethered)

The da Vinci 1.0 has an internal microSD slot on the mainboard (accessible behind the rear cover; many owners add an inexpensive microSD-to-SD ribbon extender cable routed outside the case for easy access).

1. **Card Format:** FAT16 or FAT32. Keep a backup of the factory card contents (or use a dedicated spare card).
2. **Copying Files:**
   - **Fastest:** Remove the card (with printer off or idle), copy `.gcode` files onto it from your PC, and re-insert.
   - **Over USB (no disassembly):** Use Repetier-Host / OctoPrint "Upload to SD", or send `M28 myfile.gcode` … `M29`. *(Serial upload over SoftSPI is slower than copying on a PC, so it's best for small parts.)*
3. **Starting & Controlling an SD Print:**
   - **From the LCD:** Press **OK** → **SD Card** → choose your `.gcode` file → **OK**.
   - **From USB Terminal:**
     ```gcode
     M20                ; List files on SD card
     M23 part.gcode     ; Select file
     M24                ; Start / resume print
     M25                ; Pause print
     M26                ; Stop / reset SD position
     ```
4. **Hot-Swap Safety:** If the card is removed mid-print, the firmware debounces card loss across three 100 ms ticks, cancels the print, resets the planner, and invalidates homing.

---

## 11. Essential G-code & M-code Cheat Sheet

| Command | Description |
| :--- | :--- |
| `M115` | Report firmware version (`Repetier_2.0.0dev`) and capabilities |
| `M105` | Read hotend (`T:`) and bed (`B:`) temperatures & PWM (`@:`, `B@:`) |
| `M114` | Report current X, Y, Z, E coordinates |
| `M119` | Report optical endstop states (`x_min`, `y_min`, `z_min`: `L` = open, `H` = triggered) |
| `G28` / `G28 X` | Home all axes (or a single axis) |
| `G1 P0` / `G1 P1` | Temporarily disable (`P0`) / re-enable (`P1`) destination & homing checks |
| `G90` / `G91` | Absolute (`G90`) / Relative (`G91`) XYZ positioning |
| `M82` / `M83` | Absolute (`M82`) / Relative (`M83`) extrusion mode |
| `M104 S200` / `M109 S200` | Set hotend temp (`M104` non-blocking, `M109` wait until reached) |
| `M140 S60` / `M190 S60` | Set bed temp (`M140` non-blocking, `M190` wait until reached) |
| `M303 P0 S200 R8 X` | PID autotune hotend (`P0`) at 200 °C for 8 cycles and store to RAM (`X`) |
| `M303 P1 S60 R5 X` | PID autotune bed (`P1`) at 60 °C for 5 cycles and store to RAM (`X`) |
| `M92 E99` | Adjust steps/mm in RAM (within ±20% validation bounds) |
| `M900 K0` | Set linear pressure advance (`0..1000`, scaled by `0.001`) |
| `M205` | Print all EEPROM / calibration parameters |
| `M500` | Save active settings to SD card (`/davinci2.bin`) |
| `M501` | Reload settings from SD card (`/davinci2.bin`) |
| `M502` | Restore compiled firmware defaults (does not overwrite `/davinci2.bin` until `M500`) |
| `M84` | Disable stepper motors (allows moving head/bed by hand) |
| `M112` | Immediate emergency stop (halts motion and disables all heaters) |
| `M999` | Clear a fatal-stop / decoupling fault **after** fixing the underlying cause |

---

## 12. Troubleshooting & Recovery

### Axes Ignore `G1` Movement Commands
- **Cause:** `MOVE_X_WHEN_HOMED`, `MOVE_Y_WHEN_HOMED`, and `MOVE_Z_WHEN_HOMED` are set to `1`. The LCD shows `Z???.?` until homed.
- **Fix:** Run `G28` to home first. For maintenance jogs without homing, send `G1 P0`, perform your move, then immediately send `G1 P1`.

### Extruder Motor Won't Turn
- **Cause:** Cold-extrusion safety (`MIN_EXTRUDER_TEMP 177`). Extruder moves are blocked below 177 °C.
- **Fix:** Heat the hotend above 180 °C (`M109 S200`) before extruding or retracting.

### Heater Decoupling / Fatal Stop Fault
- **Cause:** The firmware shuts down heaters immediately (and requests the hotend cooling fan) if:
  - Hotend fails to heat within **20 seconds** (`DAVINCI_HOTEND_TIMEOUT_MS`),
  - Bed fails to heat within **300 seconds** (`DAVINCI_BED_TIMEOUT_MS`),
  - A holding heater stalls > 2 °C below target across a timeout window, or
  - A thermistor reads open/shorted or exceeds maximum temperature.
- **Fix:** Inspect thermistor plugs, heater cartridge wiring, and bed cables first. Once verified safe, send `M999` (or power-cycle) to clear the fault.

### SD Card Print Aborts Mid-Job
- **Cause:** Usually an ASCII line longer than **95 bytes** (`MAX_CMD_SIZE 96`), such as an embedded slicer thumbnail or a very long comment/command, or a bad SD read.
- **Fix:** Disable G-code thumbnails in your slicer, keep comments concise, and test with a known-good FAT32 microSD card.

### Settings Not Loaded (`Rejected da Vinci settings`)
- **Cause:** `/davinci2.bin` on the SD card is from an older tag (not tag `23`), failed checksum, or has an out-of-range calibration value (see [`src/Repetier/src/davinci/settings.cpp`](../src/Repetier/src/davinci/settings.cpp)).
- **Fix:** The firmware automatically falls back to safe compiled defaults. Send `M502`, re-apply your desired calibration (e.g., `M303` PID values), and run `M500` to write a fresh `/davinci2.bin`.

### Printer Shows Up as `03eb:6124` (Blank LCD / Won't Boot)
- **Cause:** Something opened and closed the USB port at **1200 baud**, erasing flash and entering the SAM-BA bootloader.
- **Fix:** Reflash `firmware.bin` via `bossac` (`-U true -e -w -v -b -R`) following the build instructions in [`DAVINCI.md`](../DAVINCI.md), and fix the offending host software / ModemManager rule so it never touches 1200 baud again.

---

## 13. Coding Agent Playbook (Human + Agent Workflows)

This section is written specifically for coding agents (such as `agy`) assisting a human with slicing, printing, calibrating, or troubleshooting this printer over USB.

### 13.1 Division of Responsibilities

#### What the Agent CAN Do Autonomously (No Human Physical Action Needed)
- **Inspect USB & serial connectivity:**
  - `lsusb`: confirm `03eb:2424` (running Repetier 2.0 firmware) vs. `03eb:6124` (SAM-BA bootloader mode — erased/needs `bossac` flash).
  - Check `/dev/ttyACM*` device path and permissions (`dialout` group membership; if the user was recently added to `dialout` in another shell, `sudo -n` may be needed in the current session).
- **Run read-only live diagnostics (safe at any time — no motion or heat):**
  - `M115` (confirm firmware & connection)
  - `M105` (read hotend/bed temps & PWM duty `@:` / `B@:`)
  - `M114` (read current logical position)
  - `M119` (read `x_min`, `y_min`, `z_min` optical endstop states)
  - `M205` (dump active EEPROM/calibration settings)
  - `M20` (list files on the internal microSD card)
- **Slice & pre-flight validate `.gcode` files programmatically:**
  - Run CLI slicers (`orca-slicer`, `prusa-slicer`, `curaengine`, `slic3r`) or generate/modify G-code scripts.
  - Run an automated **G-code pre-flight check** (see Section 13.4 below) before any file touches the printer.
- **Execute motion, heating, PID tuning, and SD uploads — ONLY after human safety confirmation:**
  - `G28`, `G1` jogs (including `G1 P0` / `G1 P1` unhomed maintenance moves), `M104`/`M140`/`M109`/`M190`, `M303`, `M500`/`M501`/`M502`, `M28`/`M29` SD uploads, `M23`/`M24`/`M25`/`M26`, and `M112` emergency stop.
  - Interact with OctoPrint or Repetier-Server APIs if the user runs a print server.
- **Build, emulate-test, and flash firmware:**
  - Run `pio run -e davinci`, `uv run tests/davinci.py`, and `bossac` when updating firmware.

#### What the Human MUST Do Physically (Agent Cannot See or Touch)
- **Clear the build plate & enclosure:** Confirm no printed parts, tools, loose clips, or filament scraps obstruct X, Y, or Z travel before homing or starting a print.
- **Supervise first moves & homing:** Keep a hand near the physical power switch during `G28`, first moves on an unverified axis, or the first layer of a new print.
- **Manage door & top lid state:** Open both wide for **PLA**; close both for **ABS** (remember: there is **no door interlock** and **no part-cooling fan**).
- **Prepare the glass bed:** Clean glass and apply PVA glue stick, blue painter's tape, or Kapton (**mandatory for PETG** so it doesn't fuse to and chip bare glass).
- **Turn the 3 manual bed leveling thumbscrews** with paper while the agent moves the nozzle between leveling points.
- **Load/unload physical filament** into the top feed tube, check spool tangles, and visually inspect first-layer squish, nozzle ooze, or print adhesion.
- **Trigger optical endstops during testing:** Use an **opaque** object (dark plastic, loyalty/credit card, folded cardboard, or metal Allen key) — **thin white paper lets IR light pass right through** and will leave `M119` reading `L`!
- **Physical SD card swaps & hardware erase jumper (`JP1`):** Remove/insert the internal microSD card behind the rear cover if copying large files directly, or short `JP1` if manual SAM-BA recovery is ever required.
- **Inspect physical faults before clearing `M999`:** Check for burning smells, grinding/binding, loose thermistor/heater plugs, or hot/cold surfaces by touch/IR thermometer before telling the agent to send `M999`.

---

### 13.2 Hard Rules for Coding Agents Interacting with Live Hardware

1. **NEVER open or close `/dev/ttyACM0` at `1200` baud.** Always explicitly configure `termios.B115200` (8N1, raw). Opening/closing at `1200` baud triggers the Arduino Due USB erase hook and wipes firmware into SAM-BA mode!
2. **Never stall while the human is physically holding something!** If the human says they are holding a card in a sensor, touching the bed, or watching a test, run the single serial read (`M119` / `M105`) **immediately with zero extra codebase lookups or web searches first**, and output the reading right away so they can let go.
3. **Never move axes or turn on heaters unprompted.** Only execute motion/heating commands when the human has explicitly asked for them or confirmed the printer is physically clear.
4. **Always pair temporary `G1 P0` + `G91` jogs with `G1 P1` + `G90` in the same session.** Leaving destination checking off (`G1 P0`) or relative mode on (`G91`) is dangerous for subsequent commands.
5. **Start small and slow on unverified motion:** Use `5–10 mm` increments at `F180` (3 mm/s) for Z and `F1200` (20 mm/s) for X/Y before full-range moves.
6. **Never clear a thermal/fatal fault (`M999`) blindly.** Report the exact fault and `M105` readings to the human first and wait for them to confirm physical wiring/sensors are safe.
7. **Drain Repetier `wait` lines cleanly:** When idle, Repetier periodically prints `wait` over USB. Always drain stale input before sending a command and ignore `wait` lines (note: a partial `wait` can concatenate with `ok 0` as `waok 0` if not flushed). During long moves (`G28`, `M400`, `M109`, `M190`, `M303`), Repetier emits `busy:processing` — keep waiting until `ok` arrives rather than treating it as an error.

---

### 13.3 Physical Orientation Guide (For Guiding the Human)

When talking to the human looking through the **front door**:
- **X axis (print head carriage):** Home (`x_min`, `X = -33`) is on the **RIGHT** (over the drip/wipe tray). **`+X` moves LEFT.** The `x_min` optical sensor is at the right end of the X rail.
- **Y axis (gantry front-to-back):** Home (`y_min`, `Y = -12`) is at the **BACK**. **`+Y` moves FORWARD** toward the front door. The `y_min` optical sensor is at the back rail.
- **Z axis (glass build plate):** Home (`z_min`, `Z = 0`) is at the **TOP** (bed raised closest to nozzle). **`+Z` moves the glass bed DOWN** away from the nozzle. The `z_min` optical sensor is mounted at the **top-right rear**, next to the back-right vertical chrome Z guide rod, just above the black plastic Z-bed carriage wall.

---

### 13.4 Reusable Agent Snippets

#### Safe 115200-Baud Serial Command Helper (Python)
Use this pattern whenever sending commands from a shell tool — it never touches `1200` baud, drains `wait` spam, and handles `busy:processing`:

```python
import os, termios, time, select

def open_davinci(port='/dev/ttyACM0'):
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    attrs = termios.tcgetattr(fd)
    attrs[0] = 0
    attrs[1] = 0
    attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    attrs[3] = 0
    attrs[4] = termios.B115200  # NEVER B1200!
    attrs[5] = termios.B115200
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    # Flush stale 'wait' keepalive lines
    try:
        while os.read(fd, 4096):
            pass
    except BlockingIOError:
        pass
    return fd

def send_gcode(fd, cmd, timeout=10.0):
    os.write(fd, (cmd.strip() + '\n').encode('ascii'))
    buf = ""
    end = time.time() + timeout
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.1)
        if r:
            try:
                chunk = os.read(fd, 4096).decode('utf-8', errors='replace')
                buf += chunk
                if any('ok' in line.strip() for line in buf.splitlines()):
                    time.sleep(0.08)
                    try:
                        buf += os.read(fd, 4096).decode('utf-8', errors='replace')
                    except BlockingIOError:
                        pass
                    break
            except BlockingIOError:
                pass
    return [l.strip() for l in buf.splitlines() if l.strip() and l.strip() != 'wait']
```

#### Automated `.gcode` Pre-Flight Validator (Run Before Every Print!)
Agents should run a check like this on any generated or user-supplied `.gcode` file before uploading to SD or streaming over USB:

```python
import re, sys

path = sys.argv[1]
errors, warnings = [], []
has_m104_off = has_m140_off = False

with open(path, 'r', errors='replace') as f:
    for lineno, raw in enumerate(f, 1):
        line = raw.rstrip('\r\n')
        if '; thumbnail begin' in line.lower():
            errors.append(f"L{lineno}: Embedded thumbnail detected (disable thumbnails for SD!)")
        code = line.split(';', 1)[0].strip()
        if len(line.encode('ascii', errors='replace')) > 95:
            warnings.append(f"L{lineno}: Line > 95 bytes ({len(line)}B) — will abort SD print if non-comment command exceeds 95B")
        if len(code.encode('ascii', errors='replace')) > 95:
            errors.append(f"L{lineno}: Command > 95 bytes ({len(code)}B) — exceeds MAX_CMD_SIZE")
        if not code:
            continue
        if re.match(r'^G29\b', code):
            errors.append(f"L{lineno}: G29 auto-leveling is unsupported (Z_PROBE_TYPE_NONE)")
        if re.match(r'^M(42|226)\b', code):
            errors.append(f"L{lineno}: {code.split()[0]} is disabled on this firmware")
        if re.match(r'^M104\b.*\bS0(\.0*)?(\s|$)', code):
            has_m104_off = True
        if re.match(r'^M140\b.*\bS0(\.0*)?(\s|$)', code):
            has_m140_off = True
        m_t = re.match(r'^M10[49]\b.*\bS([0-9.]+)', code)
        if m_t and float(m_t.group(1)) > 250:
            warnings.append(f"L{lineno}: Hotend target {m_t.group(1)}C > 250C stock PTFE caution (hard max 270C)")
        m_b = re.match(r'^M1[49]0\b.*\bS([0-9.]+)', code)
        if m_b and float(m_b.group(1)) > 115:
            warnings.append(f"L{lineno}: Bed target {m_b.group(1)}C > 115C typical (hard max 130C)")
        if re.match(r'^G[01]\b', code):
            for axis, lo, hi in [('X', -33, 204), ('Y', -12, 205), ('Z', 0, 200)]:
                m = re.search(rf'\b{axis}(-?[0-9.]+)', code)
                if m:
                    v = float(m.group(1))
                    if not (lo <= v <= hi):
                        warnings.append(f"L{lineno}: {axis}={v} outside travel [{lo}, {hi}] (check if relative G91)")

if not has_m104_off:
    errors.append("Missing M104 S0 in End G-code (hotend will stay heated after print!)")
if not has_m140_off:
    errors.append("Missing M140 S0 in End G-code (bed will stay heated after print!)")

print(f"Checked {path}: {len(errors)} error(s), {len(warnings)} warning(s)")
for e in errors[:20]:
    print("  ERROR:", e)
for w in warnings[:20]:
    print("  WARN:", w)
sys.exit(1 if errors else 0)
```

---

### 13.5 Collaborative Playbooks

#### Playbook A: Agent-Guided 3-Point Bed Leveling
1. **Agent:** Confirm printer is idle (`M105`, `M119`), ask human to verify bed is clear and filament isn't oozing on the nozzle.
2. **Agent:** Heat bed (`M140 S60` or `S95`), wait for soak (`M190`), then home (`G28`).
3. **Loop over 3 corners** (`X20 Y180`, `X180 Y180`, `X100 Y20`):
   - **Agent:** Raises Z (`G1 Z5 F180`), moves XY (`G1 X.. Y.. F3000`), lowers to `G1 Z0.1 F180`, sends `M400`, and prompts the human.
   - **Human:** Slides printer paper under the nozzle, adjusts that corner's thumbscrew for slight drag, and says "next".
4. **Agent:** Raises Z (`G1 Z20 F180`), turns off bed if done (`M140 S0`), and disables steppers (`M84`).

#### Playbook B: Pre-Print Safety Gate
1. **Agent:** Slice or validate `.gcode` with the pre-flight script (0 errors).
2. **Agent:** Run `M105` + `M119` (confirm room/expected temps, no tripped endstops or faults).
3. **Human confirms:** Bed clear, adhesive applied (especially for PETG), correct filament loaded, door/lid **open for PLA** or **closed for ABS**.
4. **Agent:** Upload/start print and monitor initial warmup (`M105`) until the first layer begins; human visually checks first-layer adhesion.

#### Playbook C: Fault / Thermal Decoupling Triage
1. **Agent (immediately, read-only):** Query `M105` and `M119` to see whether a thermistor reads disconnected/extreme (`0 °C` / `> 270 °C`), PWM was stuck high, or an endstop is stuck `H`.
2. **Human (physical check):** Verify whether the hotend/bed is actually hot or cold, check if the hotend heatsink fan is spinning, inspect wiring plugs and optical sensor alignment/debris.
3. **Only after human confirms hardware is safe:** Agent sends `M999` (which clears `failedMode` without requesting heat) and re-checks `M105`.

---

## 14. Repository Reference Files

- [`DAVINCI.md`](../DAVINCI.md) — Architecture notes, build & ARM emulator test instructions (`tests/davinci.py`), and safety verification details.
- [`src/Repetier/src/davinci/Configuration.h`](../src/Repetier/src/davinci/Configuration.h) — Motion limits, homing, speeds, temperatures, and feature flags.
- [`src/Repetier/src/davinci/Configuration_io.h`](../src/Repetier/src/davinci/Configuration_io.h) — Stepper drivers, endstops, keypad inputs, PID heater definitions, and hotend cooler config.
- [`src/Repetier/src/davinci/pins.h`](../src/Repetier/src/davinci/pins.h) — Full ATSAM3X8E / Arduino Due pin map (including private variant indexes `92..99`).
- [`src/Repetier/src/davinci/thermistors.h`](../src/Repetier/src/davinci/thermistors.h) — Stock MODEL 0 hotend and heated bed NTC lookup tables.
- [`src/Repetier/src/davinci/settings.cpp`](../src/Repetier/src/davinci/settings.cpp) — `/davinci2.bin` SD settings loader, saver, and parameter range validation.
