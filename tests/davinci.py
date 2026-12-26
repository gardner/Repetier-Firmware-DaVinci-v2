# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "pyelftools==0.33",
#     "unicorn==2.1.4",
# ]
# ///
"""Exercise a compiled Arduino Due image without connecting a printer."""

import struct
import sys
import unittest
from collections import Counter, deque
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import (
    Uc,
    UC_ARCH_ARM,
    UC_MODE_THUMB,
    UC_MODE_MCLASS,
    UC_HOOK_CODE,
    UC_HOOK_MEM_WRITE,
)
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_SP,
    UC_ARM_REG_R3,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
)

# SAM3X8E, PIO controller A. Card detect is active low on PA25.
PIOA = 0x400E0E00
SET, CLEAR, INPUT = PIOA + 0x30, PIOA + 0x34, PIOA + 0x3C
MENU_MODE = "_ZN7Printer8menuModeE"
MOUNTED, PAUSED, PRINTING = 1, 4, 16
RETURN = 0xF0000


class DaVinci(unittest.TestCase):
    def setUp(self):
        cpu = self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        cpu.mem_map(0x80000, 512 * 1024)
        cpu.mem_map(0x20070000, 96 * 1024)
        cpu.mem_map(0x40000000, 1024 * 1024)
        with IMAGE.open("rb") as stream:
            elf = ELFFile(stream)
            for segment in elf.iter_segments():
                if segment["p_type"] == "PT_LOAD":
                    cpu.mem_write(segment["p_vaddr"], segment.data())
            self.symbol = {
                s.name: s["st_value"]
                for s in elf.get_section_by_name(".symtab").iter_symbols()
            }

        self.now = 1000
        self.pins = []
        self.card = Card()
        cpu.mem_map(0xE000E000, 4096)
        for name in self.symbol:
            if name.startswith("_ZN3Com") and "print" in name:
                self.stub(name)
        for name in (
            "__aeabi_atexit",
            "delay",
            "TimeTick_Configure",
            "trng_enable",
            "trng_read_output_data",
            "usb_task_init",
            "_ZN3HAL10setupTimerEv",
            "_ZN9UARTClass20setInterruptPriorityEm",
            "_ZN17RepetierSerialUSB5beginEl",
            "_ZN3HAL17delayMillisecondsEj",
            "_ZN7Printer16playDefaultSoundE13DefaultSounds",
            "_ZN8Commands15checkFreeMemoryEv",
            "_ZN8Commands18writeLowestFreeRAMEv",
            "_ZN6SDCard13printCardInfoEb",
        ):
            if name in self.symbol:
                self.stub(name)
        self.stub("millis", lambda *_: self.now)
        self.stub("GetTickCount", lambda *_: self.now)
        self.stub("pinMode", lambda pin, mode, _: self.pins.append((pin, mode)))
        self.stub("digitalWrite", self.card.select)
        self.cpu.hook_add(UC_HOOK_MEM_WRITE, self.card.write, begin=SET, end=CLEAR)
        self.write(INPUT, (1 << 25) | (7 << 26))  # empty slot and released keys
        self.write(0x400E123C, (1 << 29) | (1 << 30) | (1 << 19))
        for pos in range(
            self.symbol["__init_array_start"], self.symbol["__init_array_end"], 4
        ):
            self.call(self.read(pos))
        self.call("_ZN7Printer5setupEv")

    def stub(self, name, callback=None):
        def handle(cpu, address, size, data):
            if callback:
                result = callback(*(cpu.reg_read(r) for r in self.regs[:3]))
                if result is not None:
                    cpu.reg_write(UC_ARM_REG_R0, int(result))
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

        address = self.symbol[name] & ~1
        self.cpu.hook_add(UC_HOOK_CODE, handle, begin=address, end=address)

    regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)

    def addr(self, name):
        return self.symbol[name] if isinstance(name, str) else name

    def read(self, name, offset=0, fmt="I"):
        return struct.unpack(
            "<" + fmt,
            self.cpu.mem_read(self.addr(name) + offset, struct.calcsize("<" + fmt)),
        )[0]

    def write(self, name, value, offset=0, fmt="I"):
        self.cpu.mem_write(self.addr(name) + offset, struct.pack("<" + fmt, value))

    def call(self, name, *args):
        cpu = self.cpu
        cpu.reg_write(UC_ARM_REG_SP, 0x20087FF0)
        cpu.reg_write(UC_ARM_REG_LR, RETURN | 1)
        for reg, val in zip(self.regs, (*args, 0, 0, 0, 0)):
            cpu.reg_write(reg, self.addr(val))
        try:
            cpu.emu_start(self.addr(name) | 1, RETURN, count=8000000)
        except Exception as e:
            self.fail(
                f"{name} at {cpu.reg_read(UC_ARM_REG_PC):#x}, LR {cpu.reg_read(UC_ARM_REG_LR):#x}: {e}"
            )
        self.assertEqual(
            cpu.reg_read(UC_ARM_REG_PC),
            RETURN,
            f"{name} stopped at {cpu.reg_read(UC_ARM_REG_PC):#x}",
        )
        return cpu.reg_read(UC_ARM_REG_R0)

    def gcode(self, line):
        cmd, buf = 0x20086100, 0x20086200
        self.cpu.mem_write(cmd, b"\0" * 128)
        self.cpu.mem_write(buf, line.encode() + b"\0")
        self.assertTrue(
            self.call("_ZN5GCode10parseAsciiEPcb", cmd, buf, 0), f"parse failed: {line}"
        )
        self.call("_ZN8Commands12executeGCodeEP5GCode", cmd)

    def test_boot(self):
        self.assertEqual(
            [self.read("_ZN7Motion110resolutionE", 4 * i, "f") for i in range(4)],
            [80, 80, 2560, 99],
        )
        self.assertEqual(self.read("g_APinDescription", 93 * 28 + 4), 1 << 4)
        self.assertEqual(self.read(MENU_MODE, fmt="H") & MOUNTED, 0)
        self.assertFalse(self.card.reads)

    def heat(self, bed=False, adc=None):
        heater, analog, pwm, target, cold = (
            ("HeatedBed1", "IOAnalogBed1", "PWMBed1", 90, 3613)
            if bed
            else ("HeaterExtruder1", "IOAnalogExt1", "PWMExtruder1", 200, 2673)
        )
        self.write(analog, cold, 20)
        self.now += 1000
        self.call(
            "_ZN11HeatManager20setTargetTemperatureEf",
            heater,
            struct.unpack("<I", struct.pack("<f", target))[0],
        )
        self.call("_ZN11HeatManager6updateEv", heater)
        self.assertEqual(self.read(pwm, 4, "B"), 255)
        if adc is not None:
            self.now += 1000
            self.write(analog, adc, 20)
            self.call("_ZN11HeatManager6updateEv", heater)
            self.assertEqual(self.read(pwm, 4, "B"), 0)

    def test_hotend_fault(self):
        self.heat(adc=4095)

    def test_bed_fault(self):
        self.heat(bed=True, adc=0)

    def mount(self):
        self.write(INPUT, 7 << 26)
        self.call("_ZN6SDCard5mountEb", "sd", 1)
        self.assertEqual(
            self.read(MENU_MODE, fmt="H") & MOUNTED, MOUNTED, self.card.reads
        )

    def test_mount(self):
        self.mount()
        self.assertIn(0, self.card.reads)

    def capture_motor_pins(self):
        pins = Counter()

        def record(cpu, offset, size, value, data):
            pins[0x400E1000 + offset, value] += 1

        self.cpu.mem_unmap(0x400E1000, 4096)
        self.cpu.mmio_map(0x400E1000, 4096, lambda *_: 0, None, record, None)
        self.write("_ZN7Motion19axesHomedE", 7)
        return pins

    def move(self, distances):
        coords = 0x20086100
        self.cpu.mem_write(coords, struct.pack("<4f", *distances))
        self.call("_ZN7Motion122moveRelativeByOfficialEPffb", coords, 0x41A00000, 0)
        # 80 kHz stepping and 2 kHz segment preparation.
        for _ in range(1500):
            self.call("_ZN7Motion25timerEv")
            for _ in range(40):
                self.call("_ZN7Motion35timerEv")
            if not any(self.read(f"_ZN7Motion{i}6lengthE") for i in (1, 2, 3)):
                return
        self.fail("Motion queue did not drain")

    def test_default_extrusion_without_pressure_advance(self):
        pins = self.capture_motor_pins()
        self.write("HeaterExtruder1", 200, 12, "f")
        self.move([2, 0, 0, 0.1])
        self.assertEqual(pins[0x400E1430, 1 << 5], 160)
        self.assertEqual(pins[0x400E1030, 1 << 7], 10)
        self.assertEqual(self.read("_ZN7Motion18advanceKE", fmt="f"), 0)

    def test_motor_pulses_and_directions(self):
        pins = self.capture_motor_pins()
        pulses = [(0x400E1430, 1 << 5), (0x400E1430, 1 << 9), (0x400E1030, 1 << 4)]
        directions = [(0x400E1434, 1 << 4), (0x400E1430, 1 << 8), (0x400E1034, 1 << 3)]
        for axis, steps in enumerate([80, 80, 2560]):
            with self.subTest(axis=axis):
                pins.clear()
                self.move([int(i == axis) for i in range(4)])
                self.assertEqual(
                    [pins[p] for p in pulses],
                    [steps if i == axis else 0 for i in range(3)],
                )
                self.assertGreater(pins[directions[axis]], 0)

    def test_buttons(self):
        # PA27 OK, PA26 back, PC29 next, PC19 previous, PC30 right.
        for port, bit, action in [
            (INPUT, 27, 4),
            (INPUT, 26, 6),
            (0x400E123C, 29, 2),
            (0x400E123C, 19, 3),
            (0x400E123C, 30, 4),
        ]:
            with self.subTest(bit=bit):
                self.now += 300
                self.write("_ZN3GUI10nextActionE", 0)
                self.write(port, self.read(port) & ~(1 << bit))
                self.call("_ZN3GUI14handleKeypressEv")
                actual = self.read("_ZN3GUI10nextActionE")
                self.write(port, self.read(port) | (1 << bit))
                self.call("_ZN3GUI14handleKeypressEv")
                self.assertEqual(actual, action)

    def test_long_warning(self):
        rows = {}

        def capture(row, buf, _):
            rows[row] = bytes(self.cpu.mem_read(buf, 20)).split(b"\0")[0]

        self.stub("_Z8printRowhPc", capture)
        ptr = 0x20086100
        self.cpu.mem_write(ptr, b"Sensor disconnected at hotend\0")
        self.call("_Z13warningScreen9GUIActionPv", 1, ptr)
        self.assertTrue(rows[1].startswith(b"Sensor disconnected"), rows)

    def test_cold_hotend_open_circuit(self):
        # Parallel resistor leaves a disconnected hotend below full ADC scale.
        self.heat(adc=2864)

    def test_bed_overtemperature(self):
        self.heat(bed=True, adc=859)

    def test_off_command_clears_output(self):
        self.heat()
        self.call("_ZN11HeatManager20setTargetTemperatureEf", "HeaterExtruder1", 0)
        self.assertEqual(self.read("PWMExtruder1", 4), 0)

    def test_disabled_autotune_with_broken_sensor(self):
        self.write("IOAnalogExt1", 4095, 20)
        writes = []

        def observe(cpu, access, address, size, value, data):
            writes.append(value)

        output = self.addr("PWMExtruder1") + 4
        self.cpu.hook_add(UC_HOOK_MEM_WRITE, observe, begin=output, end=output)
        self.call(
            "_ZN14HeatManagerPID13autocalibrateEP5GCode", "HeaterExtruder1", 0x20086100
        )
        self.assertFalse(any(writes), writes)

    def autotune(
        self, *, bed=False, samples=(), duration=22000, tick_ms=100, store=False
    ):
        # Keep the periodic handler live, including its heater update. Only
        # advance the clock and feed the simulated ADC at each pass.
        self.write("IOAnalogExt1", 2673, 20)  # 30 C
        self.write("IOAnalogBed1", 3613, 20)
        self.stub("_ZN8Commands17printTemperaturesEv")
        self.stub("_ZN3GUI6updateEv")
        heater, analog, pwm = (
            ("HeatedBed1", "IOAnalogBed1", "PWMBed1")
            if bed
            else ("HeaterExtruder1", "IOAnalogExt1", "PWMExtruder1")
        )
        start = self.now
        trace = {}
        readings = dict(samples)

        def tick(cpu, address, size, data):
            self.now += tick_ms
            elapsed = self.now - start
            trace[elapsed] = self.read(pwm, 4)
            if elapsed in readings:
                self.write(analog, readings[elapsed], 20)
            self.write("executePeriodical", 1, fmt="B")
            if elapsed >= duration:
                self.write("_ZN7Printer16breakLongCommandE", 1, fmt="B")

        handler = self.addr("_ZN8Commands25checkForPeriodicalActionsEb") & ~1
        self.cpu.hook_add(UC_HOOK_CODE, tick, begin=handler, end=handler)
        command = 0x20086100
        self.write(command, 1024 | 512 | (8 if store else 0), fmt="H")
        self.write(command, 90 if bed else 150, 32)
        self.write(command, int(bed), 100, "B")
        self.call("_Z9MCode_303P5GCode", command)
        self.assertEqual(self.read(pwm, 4), 0)
        self.assertEqual(self.read(heater, 8, "f"), 0)
        return trace

    def test_autotune_stalled_hotend(self):
        trace = self.autotune()
        self.assertEqual(trace[19900], 255)
        self.assertLessEqual(max(trace), 20100)
        self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))

    def test_autotune_stalled_bed(self):
        trace = self.autotune(bed=True, duration=305000, tick_ms=1000)
        self.assertEqual(trace[299000], 255)
        self.assertLessEqual(max(trace), 301000)
        self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))

    def test_autotune_checks_each_heating_phase(self):
        # First cross 150 C, cool below the target, then stall on reheat.
        trace = self.autotune(samples=[(6000, 871), (12000, 1192)], duration=35000)
        self.assertEqual(trace[6100], 0)
        self.assertGreater(trace[12100], 0)
        self.assertTrue(31900 <= max(trace) <= 32100, max(trace))
        self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))

    def test_autotune_continues_while_warming_then_cancels(self):
        trace = self.autotune(samples=[(15000, 2628), (30000, 2565)], duration=42000)
        self.assertEqual(trace[42000], 255)
        self.assertFalse(self.read("_ZN7Printer10failedModeE", fmt="B"))

    def test_autotune_can_finish_normal_cycles(self):
        # Alternate 160 C and 140 C across the 150 C setpoint.
        samples = [(i * 6000, 871 if i % 2 else 1192) for i in range(1, 13)]
        trace = self.autotune(samples=samples, duration=80000)
        self.assertEqual(max(trace), 72000)
        self.assertFalse(self.read("_ZN7Printer10failedModeE", fmt="B"))

    def test_autotune_overshoot_latches_fault(self):
        trace = self.autotune(samples=[(6000, 421)])  # 200 C vs 150 C request
        self.assertEqual(max(trace), 6000)
        self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))

    def test_autotune_sensor_loss_latches_fault(self):
        trace = self.autotune(samples=[(6000, 2864)])
        self.assertEqual(max(trace), 6000)
        self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))

    def test_autotune_refuses_already_hot_sensor(self):
        self.write("IOAnalogExt1", 421, 20)  # 200 C, above default 150 C
        self.write("IOAnalogBed1", 3613, 20)
        self.stub("_ZN3GUI6updateEv")
        writes = []
        output = self.addr("PWMExtruder1") + 4
        self.cpu.hook_add(
            UC_HOOK_MEM_WRITE,
            lambda cpu, a, addr, size, val, data: writes.append(val),
            begin=output,
            end=output,
        )
        self.stub(
            "_ZN8Commands25checkForPeriodicalActionsEb",
            lambda *_: self.write("_ZN7Printer16breakLongCommandE", 1, fmt="B"),
        )
        self.call("_Z9MCode_303P5GCode", 0x20086100)
        self.assertFalse(any(writes), writes)

    def job(self, data=b"M105\n"):
        root = self.card.sectors[130] = bytearray(512)
        root[:11] = b"JOB     GCO"
        struct.pack_into("<HI", root, 26, 2, len(data))
        self.card.sectors[162] = data.ljust(512, b"\0")
        self.mount()
        name = 0x20086100
        self.cpu.mem_write(name, b"JOB.GCO\0")
        self.assertTrue(self.call("_ZN6SDCard10selectFileEPKcb", "sd", name, 1))
        self.call("_ZN6SDCard10startPrintEv", "sd")
        self.assertEqual(self.read(MENU_MODE, fmt="H"), 19)
        self.heat()

    def check_abort(self):
        self.assertEqual(self.read("PWMExtruder1", 4), 0)
        self.assertEqual(self.read("HeaterExtruder1", 8, "f"), 0)
        self.assertFalse(self.read(MENU_MODE, fmt="H") & (2 | PRINTING | PAUSED))
        self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))
        self.assertFalse(self.read("_ZN7Motion19axesHomedE"))
        self.assertFalse(self.read("_ZN7Motion16lengthE"))

    def start_sd_input(self, data):
        self.job(data)
        self.write("_ZN11GCodeSource12activeSourceE", self.addr("sdSource"))
        self.stub("_ZN3GUI6updateEv")

    def run_commands(self, count=2):
        for _ in range(count):
            self.now += 250
            self.call("_ZN8Commands11commandLoopEv")

    def check_final_shutdown(self, data):
        self.start_sd_input(data)
        self.run_commands()
        self.assertEqual(self.read(MENU_MODE, fmt="H"), MOUNTED)
        self.assertFalse(self.read("_ZN7Printer10failedModeE", fmt="B"))
        self.assertEqual(self.read("HeaterExtruder1", 8, "f"), 0)
        self.assertEqual(self.read("PWMExtruder1", 4), 0)

    def test_sd_shutdown_without_newline(self):
        self.check_final_shutdown(b"M104 S0")

    def test_sd_shutdown_with_inline_comment(self):
        self.check_final_shutdown(b"M104 S0 ;turn off")

    def test_sd_crlf_and_final_comment(self):
        self.check_final_shutdown(b"M105\r\nM104 S0;")

    def test_sd_final_command_once(self):
        self.start_sd_input(b"M105")
        calls = []
        self.stub("_ZN8Commands12executeGCodeEP5GCode", lambda *_: calls.append(True))
        self.run_commands(4)
        self.assertEqual(calls, [True])

    def check_serial_after_sd(self, data):
        self.start_sd_input(data)
        rx = deque()
        self.stub("_ZN17SerialGCodeSource13dataAvailableEv", lambda *_: int(bool(rx)))
        self.stub("_ZN17SerialGCodeSource8readByteEv", lambda *_: rx.popleft())
        self.run_commands()
        self.assertFalse(self.read(MENU_MODE, fmt="H") & PRINTING)
        rx.extend(b"M104 S0\n")
        self.run_commands(3)
        self.assertFalse(rx)
        self.assertEqual(self.read("PWMExtruder1", 4), 0)

    def test_sd_comment_cannot_swallow_serial_command(self):
        self.check_serial_after_sd(b";comment")

    def test_sd_maximum_line_at_eof(self):
        self.check_final_shutdown(b"M104 S0".ljust(95))

    def test_sd_overlong_final_line_aborts(self):
        self.check_serial_after_sd(b"G1".ljust(96))
        self.check_abort()

    def test_sd_incomplete_binary_aborts(self):
        self.start_sd_input(b"\x80\x00\x01")
        self.run_commands()
        self.check_abort()

    def test_sd_complete_binary_shutdown(self):
        # Repetier v1 binary M104 S0, followed by the two Fletcher sums.
        payload = struct.pack("<HBi", 0x482, 104, 0)
        a = b = 0
        for value in payload:
            a = (a + value) % 255
            b = (b + a) % 255
        self.check_final_shutdown(payload + bytes([a, b]))

    def test_sd_binary_bad_checksum_aborts(self):
        self.start_sd_input(b"\x80\x00\x00\x00")
        self.run_commands()
        self.check_abort()

    def test_card_loss(self):
        self.job()
        self.write("_ZN7Motion19axesHomedE", 7)
        self.write("_ZN7Motion16lengthE", 2)
        self.call("_ZN6SDCard7unmountEb", "sd", 0)
        self.check_abort()

    def test_card_loss_during_wait(self):
        self.job()
        # A brief 100 ms switch bounce must not abort an active SD print.
        self.write(INPUT, 1 << 25)
        self.write("executePeriodical", 1, fmt="B")
        self.call("_ZN8Commands25checkForPeriodicalActionsEb")
        self.assertTrue(self.read(MENU_MODE, fmt="H") & PRINTING)
        self.write(INPUT, 0)
        self.write("executePeriodical", 1, fmt="B")
        self.call("_ZN8Commands25checkForPeriodicalActionsEb")
        # Sustained card removal (3 consecutive 100 ms checks) must abort.
        self.write(INPUT, 1 << 25)
        for _ in range(3):
            self.write("executePeriodical", 1, fmt="B")
            self.call("_ZN8Commands25checkForPeriodicalActionsEb")
        self.check_abort()

    def test_read_error(self):
        self.job()
        self.stub("_ZN10FsBaseFile4readEv", lambda *_: -1)
        self.call("_ZN17SDCardGCodeSource8readByteEv", "sdSource")
        self.check_abort()

    def test_idle_removal(self):
        self.mount()
        self.heat()
        self.call("_ZN6SDCard7unmountEb", "sd", 0)
        self.assertEqual(self.read("PWMExtruder1", 4), 255)

    def usb_stream(self, data):
        rx = deque(data)
        self.stub("_ZN17RepetierSerialUSB9availableEv", lambda *_: len(rx))
        self.stub(
            "_ZN17RepetierSerialUSB4readEv",
            lambda *_: rx.popleft() if rx else 0xFFFFFFFF,
        )
        return rx

    def test_usb_long_comment_does_not_stall_serial(self):
        for prefix in (
            b";" + b"a" * 127 + b"\n",
            b";" + b"a" * 256 + b"\n",
            b"M105 ;" + b"a" * 200 + b"\n",
        ):
            with self.subTest(length=len(prefix)):
                self.setUp()
                self.heat()
                self.stub("_ZN3GUI6updateEv")
                rx = self.usb_stream(prefix + b"M104 S0\n")
                self.run_commands(10)
                self.assertFalse(rx)
                self.assertEqual(self.read("HeaterExtruder1", 8, "f"), 0)
                self.assertEqual(self.read("PWMExtruder1", 4), 0)

    def test_sd_file_upload_reports_write_sync_and_close_errors(self):
        for mode in ("good", "short", "sync", "close"):
            with self.subTest(mode=mode):
                self.setUp()
                self.stub("_ZN3GUI6updateEv")
                self.mount()
                self.settings_io()
                self.short = mode == "short"
                self.close_ok = mode != "close"
                self.stub("_ZN10FsBaseFile4syncEv", lambda *_: int(mode != "sync"))
                messages = []
                self.stub(
                    "_ZN3Com8printFLNEPKc",
                    lambda p, *_: messages.append(
                        bytes(self.cpu.mem_read(p, 32)).split(b"\0")[0]
                    ),
                )
                rx = self.usb_stream(b"M28 CHECK.GCO\nM104 S200\nM29\n")
                self.run_commands(8)
                self.assertFalse(rx)
                if mode == "good":
                    self.assertIn(b"Done saving file.", messages)
                    self.assertNotIn(b"Error writing to file", messages)
                else:
                    self.assertNotIn(b"Done saving file.", messages)
                    self.assertIn(b"Error writing to file", messages)

    def test_interrupted_sd_upload_discards_until_m29(self):
        # Card removed mid-upload must not execute remaining file commands.
        self.stub("_ZN3GUI6updateEv")
        self.write("IOAnalogExt1", 2673, 20)
        self.mount()
        self.settings_io()
        rx = self.usb_stream(b"M28 TEST.GCO\nM104 S200\nM29\nM104 S190\n")
        self.run_commands(1)  # opens TEST.GCO
        self.call("_ZN6SDCard7unmountEb", "sd", 0)  # bumped mid-upload
        self.run_commands(2)  # consumes M104 S200 (discarded) and M29 (ends discard)
        self.assertEqual(self.read("HeaterExtruder1", 8, "f"), 0.0)
        # After M29, normal commands resume.
        self.run_commands(4)
        self.assertFalse(rx)
        self.assertEqual(self.read("HeaterExtruder1", 8, "f"), 190.0)

    def test_failed_m28_open_discards_until_m29(self):
        self.stub("_ZN3GUI6updateEv")
        self.write("IOAnalogExt1", 2673, 20)
        rx = self.usb_stream(b"M28 FAIL.GCO\nM104 S200\nM29\n")
        self.run_commands(8)
        self.assertFalse(rx)
        self.assertEqual(self.read("HeaterExtruder1", 8, "f"), 0.0)

    def test_usb_write_times_out_when_host_stalls(self):
        self.stub("usb_task_cdc_isenabled", lambda *_: 1)
        self.stub("usb_task_cdc_dtr_active", lambda *_: 1)
        calls = [0]

        def tx_not_ready(*_):
            calls[0] += 1
            self.now += 5
            if calls[0] > 20:
                self.fail("RepetierSerialUSB::write blocked without timeout")
            return 0

        self.stub("udi_cdc_is_tx_ready", tx_not_ready)
        self.assertEqual(
            self.call("_ZN17RepetierSerialUSB5writeEh", "SerialUSB", ord("A")), 0
        )
        before = calls[0]
        self.assertEqual(
            self.call("_ZN17RepetierSerialUSB5writeEh", "SerialUSB", ord("B")), 0
        )
        # Subsequent bytes while still stalled must drop immediately without re-waiting.
        self.assertEqual(calls[0] - before, 1)

    def test_serial_out_of_order_discard_wraps_at_zero_not_128(self):
        self.stub("_ZN3GUI6updateEv")
        self.write("IOAnalogExt1", 2673, 20)
        self.write("IOAnalogBed1", 3613, 20)
        # Align ring buffer to 128 bytes (8 + 24*5) so M108\n starts at index 0.
        rx = self.usb_stream(b"M576 S1\n" + b"M105\n" * 24)
        self.run_commands(60)
        self.assertFalse(rx)
        rx = self.usb_stream(b"M108\nM104 S190\n")
        self.run_commands(6)
        self.assertFalse(rx)
        self.assertEqual(self.read("HeaterExtruder1", 8, "f"), 190.0)

    def test_normal_eof(self):
        self.job()
        data = bytes(
            self.call("_ZN17SDCardGCodeSource8readByteEv", "sdSource") for _ in range(5)
        )
        self.assertEqual(data, b"M105\n")
        self.assertFalse(
            self.call("_ZN17SDCardGCodeSource13dataAvailableEv", "sdSource")
        )
        self.assertEqual(self.read(MENU_MODE, fmt="H"), MOUNTED)
        self.assertFalse(self.read("_ZN7Printer10failedModeE", fmt="B"))

    def test_pause_then_resume(self):
        self.job()
        self.call("_ZN6SDCard10pausePrintEb", "sd", 0)
        self.assertEqual(self.read(MENU_MODE, fmt="H"), 23)
        self.call("_ZN6SDCard13continuePrintEv", "sd")
        self.assertEqual(self.read(MENU_MODE, fmt="H"), 19)

    def test_resume_before_park(self):
        self.job()
        self.call("_ZN6SDCard10pausePrintEb", "sd", 1)
        self.call("_ZN6SDCard13continuePrintEv", "sd")
        self.assertEqual(self.read(MENU_MODE, fmt="H"), 23)

    def test_reselection_must_succeed(self):
        self.job()
        self.call("_ZN6SDCard9stopPrintEb", "sd", 0)
        self.call("_ZN6SDCard10startPrintEv", "sd")
        self.assertFalse(self.read(MENU_MODE, fmt="H") & 2)

    def test_sd_clock_slows_for_card_identification(self):
        # Count CPU instructions between PA19 edges. This detects a missing
        # delay or rate switch without pretending Unicorn models wall time.
        steps = 0
        edges = []

        def count(cpu, address, size, data):
            nonlocal steps
            steps += 1

        def clock(cpu, access, address, size, value, data):
            if value & (1 << 19):
                edges.append(steps)

        self.cpu.hook_add(UC_HOOK_CODE, count)
        self.cpu.hook_add(UC_HOOK_MEM_WRITE, clock, begin=SET, end=CLEAR)
        self.mount()
        gaps = [b - a for a, b in zip(edges, edges[1:])]
        # First 74 clock cycles precede CMD0. Last cycles read the boot sector.
        slow = min(gaps[2:140])
        fast = min(gaps[-140:])
        self.assertGreaterEqual(slow, 100, (slow, fast))
        self.assertGreaterEqual(fast, 11, (slow, fast))
        self.assertLess(fast, slow)

    def snapshot(self):
        return self.cpu.mem_read(self.addr("_ZN3HAL13virtualEepromE"), 4096)

    def record(self, x=82.0):
        data = self.snapshot()
        struct.pack_into("<f", data, self.read("_ZN7Motion18eprStartE"), x)
        return self.checksum(data)

    def checksum(self, data):
        end = self.read("_ZN6EEPROM11reservedEndE")
        data[1] = (sum(data[:end]) - data[1]) & 255
        return data

    def settings_io(self, data=None):
        self.data = data
        self.writes = []
        self.paths = []
        self.short = False
        self.close_ok = True

        def open_file(file, path, flags):
            self.paths.append(bytes(self.cpu.mem_read(path, 24)).split(b"\0")[0])
            self.write(file, 0x08, 0, "B")  # FatFile::FILE_ATTR_FILE
            self.write(file, 0, 1, "B")  # FatFile::m_error
            self.write(file, file, 56)  # FsBaseFile::m_fFile in this SAM build
            return 1

        def read_file(file, buf, length):
            value = self.data[:length]
            self.cpu.mem_write(buf, bytes(value))
            return len(value)

        def write_file(file, buf, length):
            self.writes.append(bytes(self.cpu.mem_read(buf, length)))
            return length - int(self.short)

        self.stub("_ZN10FsBaseFile4openEPKci", open_file)
        self.stub("_ZN7FatFile4readEPvj", read_file)
        self.stub("_ZN7FatFile5writeEPKvj", write_file)
        self.stub("_ZN10FsBaseFile5closeEv", lambda *_: self.close_ok)

    def test_invalid_files_cannot_change_calibration(self):
        self.mount()
        original = self.snapshot()
        valid = self.record()
        self.settings_io()
        corrupted = valid.copy()
        corrupted[3] ^= 1
        # A bed-sized timeout on the hotend would delay loss-of-heat detection.
        late_fault = valid.copy()
        offset = late_fault.index(struct.pack("<If", 20000, 20.0))
        struct.pack_into("<I", late_fault, offset, 300000)
        for data in (
            b"",
            valid[:140],
            valid + b"x",
            corrupted,
            self.checksum(late_fault),
            self.record(0),
            self.record(float("inf")),
            self.record(float("nan")),
        ):
            with self.subTest(length=len(data)):
                self.data = data
                self.call("_ZN3HAL12importEEPROMEv")
                self.assertTrue(self.snapshot() == original)
                self.assertEqual(self.read("_ZN7Motion110resolutionE", fmt="f"), 80)
        self.now += 20000
        self.call("_ZN3HAL10syncEEPROMEv")
        self.assertFalse(self.writes)

    def test_valid_settings_need_init_and_use_separate_file(self):
        self.mount()
        self.settings_io(self.record())
        self.call("_ZN3HAL12importEEPROMEv")
        self.assertEqual(self.paths, [b"/davinci2.bin"])
        self.assertEqual(self.read("_ZN7Motion110resolutionE", fmt="f"), 80)
        self.call("_ZN6EEPROM4initEv")
        self.assertEqual(self.read("_ZN7Motion110resolutionE", fmt="f"), 82)

    def test_failed_save_retries_with_backoff(self):
        self.mount()
        self.settings_io()
        self.short = True
        self.call("_Z9MCode_500P5GCode")
        self.assertEqual(len(self.writes), 1)
        self.short = False
        self.close_ok = False
        for tick, count in [(14000, 1), (17000, 2), (18000, 2), (34000, 3), (55000, 3)]:
            self.now = tick
            if tick == 34000:
                self.close_ok = True
            self.call("_ZN3HAL10syncEEPROMEv")
            self.assertEqual(len(self.writes), count)
        self.assertEqual(self.paths, [b"/davinci2.bin"] * 3)
        self.assertEqual(self.writes[-1], self.snapshot())

    def test_card_change_suspends_writes(self):
        self.mount()
        self.settings_io()
        self.close_ok = False
        self.call("_Z9MCode_500P5GCode")
        self.assertEqual(len(self.writes), 1)
        self.call("_ZN6SDCard7unmountEb", "sd", 0)
        self.mount()
        self.now += 20000
        self.call("_ZN3HAL10syncEEPROMEv")
        self.assertEqual(len(self.writes), 1)

    def test_read_calibration_via_fat16(self):
        data = self.record()
        fat = bytearray(512)
        struct.pack_into("<10H", fat, 0, 0xFFF8, 0xFFFF, *range(3, 10), 0xFFFF)
        self.card.sectors[2] = self.card.sectors[66] = fat
        root = self.card.sectors[130] = bytearray(512)
        root[:11] = b"DAVINCI2BIN"
        struct.pack_into("<HI", root, 26, 2, len(data))
        for i in range(8):
            self.card.sectors[162 + i] = data[i * 512 : i * 512 + 512]
        self.mount()
        self.assertNotIn(130, self.card.reads)
        self.call("_ZN3HAL12importEEPROMEv")
        self.call("_ZN6EEPROM4initEv")
        self.assertEqual(self.read("_ZN7Motion110resolutionE", fmt="f"), 82)
        self.assertIn(169, self.card.reads)

    def test_lcd_save(self):
        self.mount()
        self.settings_io()
        self.call("_Z12directAction9GUIActionPv", 4, 10)
        self.assertEqual(self.writes, [self.snapshot()])

    def test_explicit_save_without_sd(self):
        self.assertFalse(self.call("_ZN3HAL10saveEEPROMEv"))

    def test_endstops_independent_active_high(self):
        for addr, bit, axis in [
            (0x400E143C, 7, "X"),
            (INPUT, 1, "Y"),
            (0x400E103C, 9, "Z"),
        ]:
            self.write(addr, 1 << bit)
            self.call("_Z14updateEndstopsv")
            for other in "XYZ":
                self.assertEqual(self.read(f"endstop{other}Min", 8), int(axis == other))
            self.write(addr, 0)
        self.call("_Z14updateEndstopsv")
        self.assertFalse(any(self.read(f"endstop{axis}Min", 8) for axis in "XYZ"))

    def test_adc_and_thermistor_tables(self):
        # Simulate the two end-of-conversion flags and run the PWM timer ISR.
        self.write(0x400C0030, 3 << 13)
        self.write(0x400C0084, 2673)
        self.write(0x400C0088, 3722)
        for _ in range(34):
            self.call("TC1_Handler")
        self.assertEqual(self.read("IOAnalogExt1", 20), 2673)
        self.assertEqual(self.read("IOAnalogBed1", 20), 3722)
        self.now += 1000
        for name, expected in (("HeaterExtruder1", 30), ("HeatedBed1", 20)):
            self.call("_ZN11HeatManager6updateEv", name)
            self.assertEqual(self.read(name, 12, "f"), expected)

    def test_adc_uses_only_bed_and_hotend_channels(self):
        self.assertEqual(self.read(0x400C0010), 0x6000)
        self.assertEqual(self.read(0x400C0014), 0x9FFF)

    def test_repeated_targets_do_not_defer_heat_fault(self):
        self.heat()
        self.now += 15000
        self.call(
            "_ZN11HeatManager20setTargetTemperatureEf", "HeaterExtruder1", 0x43480000
        )
        self.now += 5100
        self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
        self.assertEqual(self.read("PWMExtruder1", 4), 0)
        self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))

    def test_bed_no_rise_stops_heating(self):
        self.heat(bed=True)
        self.now += 300100
        self.call("_ZN11HeatManager6updateEv", "HeatedBed1")
        self.assertEqual(self.read("PWMBed1", 4), 0)
        self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))

    def test_hotend_no_rise_stops_heating(self):
        self.heat()
        self.now += 20100
        self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
        self.assertEqual(self.read("PWMExtruder1", 4), 0)
        self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))

    def test_stalled_hotend_below_target_trips_fault(self):
        # Rise into the PID control band (190 C for a 200 C target) then stall.
        self.heat()
        for step in range(1, 450):
            self.now += 100
            if step == 100:
                self.write("IOAnalogExt1", 508, 20)  # 190 C
            self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
            if self.read("_ZN7Printer10failedModeE", fmt="B"):
                break
        self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))
        self.assertEqual(self.read("PWMExtruder1", 4), 0)

    def test_small_step_heat_stall_trips_fault(self):
        # Starting 5 C below target must still require a temperature rise.
        self.write("IOAnalogExt1", 421, 20)  # 200 C
        self.gcode("M104 S205")
        for _ in range(250):
            self.now += 100
            self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
            if self.read("_ZN7Printer10failedModeE", fmt="B"):
                break
        self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))
        self.assertEqual(self.read("PWMExtruder1", 4), 0)

    def test_stalled_bed_below_target_trips_fault(self):
        # Rise to ~85 C (within bed decouple variance of 10 K) then stall.
        self.heat(bed=True)
        for step in range(1, 650):
            self.now += 1000
            if step == 10:
                self.write("IOAnalogBed1", 2596, 20)  # ~85 C
            self.call("_ZN11HeatManager6updateEv", "HeatedBed1")
            if self.read("_ZN7Printer10failedModeE", fmt="B"):
                break
        self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))
        self.assertEqual(self.read("PWMBed1", 4), 0)

    def test_holding_heater_stays_active_near_target_and_trips_if_stuck_low(self):
        self.heat()
        self.write("IOAnalogExt1", 421, 20)  # reach 200 C target
        for _ in range(300):
            self.now += 100
            self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
        self.assertFalse(self.read("_ZN7Printer10failedModeE", fmt="B"))
        # Drop 10 C below target (still inside decoupleVariance=20) and stay stuck.
        self.write("IOAnalogExt1", 508, 20)  # 190 C
        for _ in range(250):
            self.now += 100
            self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
            if self.read("_ZN7Printer10failedModeE", fmt="B"):
                break
        self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))
        self.assertEqual(self.read("PWMExtruder1", 4), 0)

    def test_wait_for_target_uses_elapsed_time(self):
        offset = self.snapshot().index(struct.pack("<If", 20000, 20.0)) - 5
        for start, reached_at, expect_fault in (
            (1000, None, True),
            (2100000000, 500, False),
        ):
            with self.subTest(start=start):
                self.setUp()
                self.stub("_ZN3GUI6updateEv")
                self.stub("_ZN8Commands17printTemperaturesEv")
                self.write("IOAnalogExt1", 2673, 20)
                self.write("IOAnalogBed1", 3613, 20)
                self.gcode(f"M206 T2 P{offset + 21} S2000")
                self.now = start
                elapsed = [0]

                def tick(cpu, address, size, data):
                    self.now += 100
                    elapsed[0] = self.now - start
                    if reached_at is not None and elapsed[0] >= reached_at:
                        self.write("IOAnalogExt1", 421, 20)  # 200 C
                    self.write("executePeriodical", 1, fmt="B")
                    if elapsed[0] >= 5000:
                        self.write("_ZN7Printer16breakLongCommandE", 1, fmt="B")

                handler = self.addr("_ZN8Commands25checkForPeriodicalActionsEb") & ~1
                self.cpu.hook_add(UC_HOOK_CODE, tick, begin=handler, end=handler)
                self.gcode("M109 S200")
                self.assertEqual(
                    bool(self.read("_ZN7Printer10failedModeE", fmt="B")), expect_fault
                )
                if expect_fault:
                    self.assertTrue(2000 <= elapsed[0] <= 2200, elapsed[0])
                else:
                    self.assertTrue(1000 <= elapsed[0] <= 1200, elapsed[0])

    def test_autotune_store_updates_derived_gains(self):
        samples = [(i * 6000, 871 if i % 2 else 1192) for i in range(1, 13)]
        self.autotune(samples=samples, duration=80000, store=True)
        i_gain = self.read("HeaterExtruder1", 120, "f")
        d_gain = self.read("HeaterExtruder1", 124, "f")
        ki = self.read("HeaterExtruder1", 144, "f")
        kd = self.read("HeaterExtruder1", 148, "f")
        self.assertAlmostEqual(ki, i_gain * 1.0, places=4)
        self.assertAlmostEqual(kd, d_gain / 1.0, places=3)

    def test_no_heater_restart_while_failed(self):
        self.write("IOAnalogExt1", 2673, 20)
        self.write("_ZN7Printer10failedModeE", 1, fmt="B")
        self.call(
            "_ZN11HeatManager20setTargetTemperatureEf", "HeaterExtruder1", 0x43480000
        )
        self.now += 1000
        self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
        self.assertEqual(self.read("PWMExtruder1", 4), 0)
        self.assertEqual(self.read("HeaterExtruder1", 8, "f"), 0)

    def test_no_automatic_restart_after_heat_fault(self):
        self.heat()
        self.now += 20100
        self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
        for _ in range(3):
            self.now += 1000
            self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
        self.call(
            "_ZN11HeatManager20setTargetTemperatureEf", "HeaterExtruder1", 0x43480000
        )
        self.now += 1000
        self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
        self.assertEqual(self.read("_ZN7Printer10failedModeE", fmt="B"), 1)
        self.assertEqual(self.read("PWMExtruder1", 4), 0)
        self.call("_Z9MCode_999P5GCode", 0x20086100)
        self.now += 1000
        self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
        self.assertEqual(self.read("HeaterExtruder1", 8, "f"), 0)
        self.assertEqual(self.read("PWMExtruder1", 4), 0)

    def test_invalid_target_cancels_heating(self):
        for value in (float("nan"), float("inf"), 300):
            self.heat()
            bits = struct.unpack("<I", struct.pack("<f", value))[0]
            self.call(
                "_ZN11HeatManager20setTargetTemperatureEf", "HeaterExtruder1", bits
            )
            self.assertEqual(self.read("PWMExtruder1", 4), 0)
            self.assertEqual(self.read("HeaterExtruder1", 8, "f"), 0)

    def test_no_heat_before_first_conversion(self):
        self.now += 1000
        self.call(
            "_ZN11HeatManager20setTargetTemperatureEf", "HeaterExtruder1", 0x43480000
        )
        self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
        self.assertEqual(self.read("PWMExtruder1", 4), 0)

        # A demand made before a valid sample must not arm the heater.
        self.now += 1000
        self.write("IOAnalogExt1", 2673, 20)
        self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
        self.assertEqual(self.read("PWMExtruder1", 4), 0)

    def test_failed_seek_aborts_active_job(self):
        self.job()
        self.stub("_ZN7FatFile7seekSetEm", lambda *_: 0)
        ptr = 0x20086100
        self.write(ptr, 1024, fmt="H")  # hasS
        self.write(ptr, 2, 32)
        self.call("_Z8MCode_26P5GCode", ptr)
        self.check_abort()

    def edit_setting(self, offset, value):
        # M206 T3 P<offset> X... in this build's GCode layout.
        command = 0x20086100
        self.write(command, 512 | 2048 | 8, fmt="H")
        self.write(command, offset, 36)
        self.write(command, 3, 100, "B")
        self.write(command, value, 12, "f")
        self.call("_Z9MCode_206P5GCode", command)

    def test_bad_settings_edit_preserves_live_calibration(self):
        start = self.read("_ZN7Motion18eprStartE")
        for value in (82, 0, float("nan")):
            self.edit_setting(start, value)
            self.assertEqual(self.read("_ZN7Motion110resolutionE", fmt="f"), 82)
        self.edit_setting(start + 96, -15)
        self.assertEqual(self.read("_ZN7Motion119homeEndstopDistanceE", fmt="f"), 0)

    def test_settings_edits_use_current_travel_limits(self):
        start = self.read("_ZN7Motion18eprStartE")
        self.edit_setting(start + 84, 200)  # X max, previously 204
        self.assertEqual(self.read("_ZN7Motion16maxPosE", fmt="f"), 200)
        self.edit_setting(start + 373, 203)  # Park X before the deferred store
        self.assertEqual(self.read("_ZN7Motion112parkPositionE", fmt="f"), 0)
        self.edit_setting(start + 373, 190)
        self.assertEqual(self.read("_ZN7Motion112parkPositionE", fmt="f"), 190)

    def test_settings_reject_invalid_motion_fields(self):
        # Use a real encoded image, with a correct checksum on every mutation.
        start = self.read("_ZN7Motion18eprStartE")
        original = self.record()
        extruder = original.index(struct.pack("<fff", 99.0, 20.0, 50.0))
        for field, offset, value in (
            ("X backoff", start + 96, -15),
            ("Z backoff", start + 296, 50),
            ("X park", start + 373, 999),
            ("Y park", start + 377, float("inf")),
            ("Z raise", start + 381, -40),
            ("retract speed", start + 396, 0),
            ("tool offset", extruder - 4, float("nan")),
            ("E jerk", extruder + 4, -1),
            ("E speed", extruder + 8, -5),
            ("E acceleration", extruder + 12, 0),
            ("advance", extruder + 16, float("inf")),
            ("diameter", extruder + 20, 0),
        ):
            with self.subTest(field=field):
                data = original.copy()
                struct.pack_into("<f", data, offset, value)
                self.cpu.mem_write(0x20085000, bytes(self.checksum(data)))
                self.assertFalse(self.call("_ZN3HAL11validEEPROMEPKc", 0x20085000))

    def test_settings_cannot_distort_unlevelled_travel(self):
        data = self.record()
        start = self.read("_ZN7Motion18eprStartE")
        struct.pack_into("<f", data, start + 337, 2)  # X coefficient of the 3x3 matrix
        self.mount()
        self.settings_io(self.checksum(data))
        before = self.read("_ZN7Motion16rotMaxE", fmt="f")
        self.call("_ZN3HAL12importEEPROMEv")
        self.call("_ZN6EEPROM4initEv")
        self.assertEqual(self.read("_ZN7Motion16rotMaxE", fmt="f"), before)
        self.assertEqual(self.read("_ZN7Motion110resolutionE", fmt="f"), 80)

    def test_settings_accept_explicit_pressure_calibration(self):
        data = self.record()
        extruder = data.index(struct.pack("<fff", 99.0, 20.0, 50.0))
        struct.pack_into("<f", data, extruder + 16, 35)
        self.mount()
        self.settings_io(self.checksum(data))
        self.call("_ZN3HAL12importEEPROMEv")
        self.call("_ZN6EEPROM4initEv")
        self.call("_ZN4Tool10selectToolElb", 0, 1)
        self.assertEqual(self.read("_ZN7Motion18advanceKE", fmt="f"), 35)

    def test_settings_do_not_reimport_legacy_advance(self):
        data = self.record()
        extruder = data.index(struct.pack("<fff", 99.0, 20.0, 50.0))
        struct.pack_into("<f", data, extruder + 16, 177)
        data[0] = 21
        self.mount()
        self.settings_io(self.checksum(data))
        self.call("_ZN3HAL12importEEPROMEv")
        self.call("_ZN6EEPROM4initEv")
        self.call("_ZN4Tool10selectToolElb", 0, 1)
        self.assertEqual(self.read("_ZN7Motion18advanceKE", fmt="f"), 0)
        self.assertEqual(self.read("_ZN7Motion110resolutionE", fmt="f"), 80)
        self.assertFalse(self.writes)

    def test_live_mcodes_reject_invalid_calibration(self):
        for cmd in (
            "M92 X0",
            "M92 X-10",
            "M92 E0",
            "M92 E200",
            "M200 D0",
            "M200 D3.5",
            "M201 X0",
            "M201 X5000",
            "M202 X-5",
            "M202 Z0",
            "M203 X-60",
            "M203 Z600",
            "M204 X-30",
            "M204 Y-1",
            "M204 Z20000",
            "M207 X-1",
            "M207 Z100",
            "M218 X80",
            "M218 Y-1",
            "M218 Z2",
            "M900 K5000",
            "M900 W0.4 H0.2 D0",
            "M900 W-0.4 H0.2 D1.75",
            "M900 R-1",
        ):
            with self.subTest(cmd=cmd):
                self.gcode(cmd)
        self.assertEqual(self.read("_ZN7Motion110resolutionE", 0, "f"), 80.0)
        self.assertEqual(self.read("_ZN7Motion110resolutionE", 12, "f"), 99.0)
        self.assertEqual(self.read("_ZN7Motion115maxAccelerationE", 0, "f"), 1000.0)
        self.assertEqual(
            self.read("_ZN7Motion121maxTravelAccelerationE", 0, "f"), 1000.0
        )
        self.assertEqual(self.read("_ZN7Motion111maxFeedrateE", 0, "f"), 200.0)
        self.assertEqual(self.read("_ZN7Motion111maxFeedrateE", 8, "f"), 5.0)
        self.assertEqual(self.read("_ZN7Motion17maxYankE", 0, "f"), 10.0)
        self.assertAlmostEqual(
            self.read("_ZN7Motion17maxYankE", 8, "f"), 0.3, places=5
        )
        self.assertEqual(self.read("HeaterExtruder1", 116, "f"), 14.0)
        self.assertAlmostEqual(self.read("HeaterExtruder1", 120, "f"), 0.6, places=5)
        self.assertEqual(self.read("HeaterExtruder1", 124, "f"), 24.0)
        self.assertEqual(self.read("_ZN7Motion110toolOffsetE", 0, "f"), 0.0)
        self.assertEqual(self.read("_ZN7Motion18advanceKE", fmt="f"), 0.0)
        self.assertEqual(self.read("_ZN7Motion114advanceEDRatioE", fmt="f"), 0.0)
        # Valid edits must still apply.
        self.gcode("M92 X82 E101")
        self.gcode("M204 X4.5 Y1.5 Z30")
        self.gcode("M900 K25 W0.4 H0.2 D1.75")
        self.assertEqual(self.read("_ZN7Motion110resolutionE", 0, "f"), 82.0)
        self.assertEqual(self.read("_ZN7Motion110resolutionE", 12, "f"), 101.0)
        self.assertEqual(self.read("HeaterExtruder1", 116, "f"), 4.5)
        self.assertEqual(self.read("_ZN7Motion18advanceKE", fmt="f"), 25.0)
        self.assertGreater(self.read("_ZN7Motion114advanceEDRatioE", fmt="f"), 0.0)

    def test_failed_m500_preserves_saved_ram_settings_for_m501(self):
        self.mount()
        self.settings_io()
        self.gcode("M92 X82")
        self.gcode("M500")
        self.assertEqual(len(self.writes), 1)
        start = self.read("_ZN7Motion18eprStartE")
        self.assertEqual(struct.unpack_from("<f", self.snapshot(), start)[0], 82.0)
        # Force an invalid live value directly to test M500 defense-in-depth.
        self.write("_ZN7Motion110resolutionE", 0.0, fmt="f")
        self.gcode("M500")
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(struct.unpack_from("<f", self.snapshot(), start)[0], 82.0)
        self.gcode("M501")
        self.assertEqual(self.read("_ZN7Motion110resolutionE", fmt="f"), 82.0)

    def test_m502_restores_active_extruder_settings_and_motor(self):
        extruder = self.snapshot().index(struct.pack("<fff", 99.0, 20.0, 50.0))
        self.gcode(f"M206 T3 P{extruder} X104")
        self.gcode(f"M206 T3 P{extruder + 8} X32")
        self.gcode(f"M206 T3 P{extruder + 16} X50")
        self.assertEqual(self.read("_ZN7Motion110resolutionE", 12, "f"), 104.0)
        self.assertEqual(self.read("_ZN7Motion111maxFeedrateE", 12, "f"), 32.0)
        self.assertEqual(self.read("_ZN7Motion18advanceKE", fmt="f"), 50.0)
        self.gcode("M502")
        self.assertEqual(self.read("_ZN7Motion110resolutionE", 12, "f"), 99.0)
        self.assertEqual(self.read("_ZN7Motion111maxFeedrateE", 12, "f"), 50.0)
        self.assertEqual(self.read("_ZN7Motion18advanceKE", fmt="f"), 0.0)
        self.assertEqual(
            self.read("_ZN7Motion16motorsE", 12), self.addr("E1Motor")
        )
        pins = self.capture_motor_pins()
        self.write("HeaterExtruder1", 200, 12, "f")
        self.move([2, 0, 0, 0.1])
        self.assertEqual(pins[0x400E1030, 1 << 7], 10)

    def test_lcd_menus_enforce_valid_calibration_ranges(self):
        self.mount()
        self.settings_io()
        self.stub("_ZN3GUI6updateEv")
        self.write("_ZN3GUI16nextActionRepeatE", 1)
        self.call("_Z20menuExtruderMaxSpeed9GUIActionPv", 2, "ToolExtruder1")
        self.assertEqual(self.read("_ZN7Motion111maxFeedrateE", 12, "f"), 50.0)
        # Single-tool da Vinci omits XYZ tool-offset pages from the extruder menu.
        for axis in "XYZ":
            self.assertNotIn(f"_Z15menuToolOffset{axis}9GUIActionPv", self.symbol)
        self.write("_ZN3GUI16nextActionRepeatE", 500)
        self.call("_Z15menuSetDriveMin9GUIActionPv", 3, "HeaterExtruder1")
        self.call("_Z15menuSetDriveMax9GUIActionPv", 2, "HeaterExtruder1")
        self.assertGreaterEqual(self.read("HeaterExtruder1", 132, "f"), 0.0)
        self.assertLessEqual(self.read("HeaterExtruder1", 136, "f"), 255.0)
        self.gcode("M500")
        self.assertEqual(len(self.writes), 1)

    def test_m203_accepts_exact_maximum_feedrates(self):
        self.gcode("M203 X6000 Y6000 Z120 E1200")
        self.gcode("M203 X12000 Y12000 Z300 E3000")
        self.assertEqual(
            [self.read("_ZN7Motion111maxFeedrateE", 4 * i, "f") for i in range(4)],
            [200.0, 200.0, 5.0, 50.0],
        )

    def test_inch_mode_cannot_bypass_calibration_limits(self):
        self.gcode("G20")
        for cmd in ("M92 X80", "M201 X500", "M202 X500", "M207 X50"):
            self.gcode(cmd)
        self.assertEqual(self.read("_ZN7Motion110resolutionE", 0, "f"), 80.0)
        self.assertEqual(self.read("_ZN7Motion115maxAccelerationE", 0, "f"), 1000.0)
        self.assertEqual(
            self.read("_ZN7Motion121maxTravelAccelerationE", 0, "f"), 1000.0
        )
        self.assertEqual(self.read("_ZN7Motion17maxYankE", 0, "f"), 10.0)
        # Valid inch value (3.2 * 25.4 = 81.28 steps/mm) must still apply.
        self.gcode("M92 X3.2")
        self.assertAlmostEqual(
            self.read("_ZN7Motion110resolutionE", 0, "f"), 81.28, places=3
        )

    def test_wait_for_target_exits_when_turned_off_or_failed(self):
        self.stub("_ZN3GUI6updateEv")
        self.stub("_ZN8Commands17printTemperaturesEv")
        self.write("IOAnalogExt1", 2673, 20)
        self.write("IOAnalogBed1", 3613, 20)
        ticks = [0]

        def tick(cpu, address, size, data):
            ticks[0] += 1
            self.now += 100
            if ticks[0] == 2:
                self.write("HeaterExtruder1", 0.0, 8, "f")
            if ticks[0] >= 10:
                self.write("_ZN7Printer16breakLongCommandE", 1, fmt="B")

        handler = self.addr("_ZN8Commands25checkForPeriodicalActionsEb") & ~1
        self.cpu.hook_add(UC_HOOK_CODE, tick, begin=handler, end=handler)
        self.gcode("M109 S200")
        self.assertLessEqual(ticks[0], 3)

    def test_m502_does_not_auto_overwrite_saved_sd_settings(self):
        self.mount()
        self.settings_io()
        self.gcode("M92 X82")
        self.gcode("M500")
        self.assertEqual(len(self.writes), 1)
        self.gcode("M502")
        for _ in range(12):
            self.now += 100
            self.call("_ZN6EEPROM12timerHandlerEv")
        self.now += 20000
        self.call("_ZN3HAL10syncEEPROMEv")
        self.assertEqual(len(self.writes), 1)
        start = self.read("_ZN7Motion18eprStartE")
        self.assertEqual(struct.unpack_from("<f", self.snapshot(), start)[0], 82.0)

    def test_m206_rejects_baudrate_change_and_m501_reports_failure_accurately(self):
        self.mount()
        self.settings_io()
        self.gcode("M206 T2 P4 S9600")
        self.assertEqual(self.read("baudrate"), 115200)
        self.gcode("M500")
        self.assertEqual(len(self.writes), 1)
        msgs = []
        self.stub(
            "_ZN3Com12printInfoFLNEPKc",
            lambda p, *_: msgs.append(
                bytes(self.cpu.mem_read(p, 40)).split(b"\0")[0]
            ),
        )
        self.write("_ZN3HAL13virtualEepromE", 0, 0, "B")
        self.gcode("M501")
        self.assertNotIn(b"Configuration loaded from EEPROM.", msgs)

    def test_m226_disabled_and_g4_breaks_on_fault(self):
        self.pins.clear()
        self.gcode("M226 X0 P16 S1")
        self.assertFalse(self.pins)
        ticks = [0]

        def tick(cpu, address, size, data):
            ticks[0] += 1
            self.now += 100
            if ticks[0] == 2:
                self.write("_ZN7Printer10failedModeE", 1, fmt="B")
            if ticks[0] >= 10:
                self.now += 70000

        handler = self.addr("_ZN8Commands25checkForPeriodicalActionsEb") & ~1
        self.cpu.hook_add(UC_HOOK_CODE, tick, begin=handler, end=handler)
        self.gcode("G4 S60")
        self.assertLessEqual(ticks[0], 3)

    def test_home_button_returns_to_start(self):
        self.write("_ZN3GUI12curBootStateE", 2, fmt="B")  # GUIBootState::READY
        self.write("_ZN3GUI5levelE", 2)
        self.write(INPUT, self.read(INPUT) & ~(1 << 28))
        # ISR keypress handler must defer menu mutation to main-loop GUI::update().
        self.call("_ZN3GUI14handleKeypressEv")
        self.assertEqual(self.read("_ZN3GUI5levelE"), 2)
        self.stub("_ZN3GUI14handleKeypressEv")
        self.stub("_ZN3GUI7refreshEv")
        self.call("_ZN3GUI6updateEv")
        self.assertEqual(self.read("_ZN3GUI5levelE"), 0)

    def test_watchdog_mr_written_once_with_configured_interval(self):
        writes = []
        wdt_cr, wdt_mr = 0x400E1A50, 0x400E1A54
        self.cpu.hook_add(
            UC_HOOK_MEM_WRITE,
            lambda cpu, acc, addr, sz, val, _: writes.append((addr, val)),
            begin=wdt_cr,
            end=wdt_mr + 3,
        )
        self.call("_ZN7Printer5setupEv")
        mr_writes = [val for addr, val in writes if addr == wdt_mr]
        cr_writes = [val for addr, val in writes if addr == wdt_cr]
        self.assertEqual(mr_writes, [0x14002400], [hex(v) for v in mr_writes])
        self.assertIn(0xA5000001, cr_writes)

    def test_automount_defers_while_printing(self):
        # Card inserted mid-USB print must wait until printing ends.
        self.write(INPUT, 7 << 26)  # card present (PA25 low)
        self.call("_ZN7Printer11setPrintingEh", 1)
        self.call("_ZN6SDCard9automountEv", "sd")
        self.now += 500
        self.call("_ZN6SDCard9automountEv", "sd")
        self.assertEqual(self.read(MENU_MODE, fmt="H") & MOUNTED, 0)
        self.call("_ZN7Printer11setPrintingEh", 0)
        self.call("_ZN6SDCard9automountEv", "sd")
        self.now += 500
        self.call("_ZN6SDCard9automountEv", "sd")
        self.assertEqual(self.read(MENU_MODE, fmt="H") & MOUNTED, MOUNTED)

    def test_no_resume_via_printer_during_park(self):
        self.job()
        self.call("_ZN6SDCard10pausePrintEb", "sd", 1)
        self.call("_ZN7Printer13continuePrintEv")
        self.assertEqual(self.read(MENU_MODE, fmt="H"), 23)

    def test_fault_reset_does_not_replay_sd_file(self):
        self.job()
        self.stub("_ZN10FsBaseFile4readEv", lambda *_: -1)
        self.call("_ZN17SDCardGCodeSource8readByteEv", "sdSource")
        self.write("_ZN7Printer10failedModeE", 0, fmt="B")
        self.call("_ZN6SDCard10startPrintEv", "sd")
        self.assertEqual(self.read(MENU_MODE, fmt="H"), MOUNTED)

    def test_stock_cooler_stays_on_during_heat_and_sensor_loss(self):
        self.heat()
        update = "_ZN19CoolerManagerHeater6updateEv"
        self.call(update, "ExtruderCooler")
        self.assertEqual(self.read("CoolerFan", 4), 255)
        self.call("_ZN11HeatManager20setTargetTemperatureEf", "HeaterExtruder1", 0)
        self.write("IOAnalogExt1", 2864, 20)
        self.call(update, "ExtruderCooler")
        self.assertEqual(self.read("CoolerFan", 4), 255)
        self.write("IOAnalogExt1", 2673, 20)
        self.call(update, "ExtruderCooler")
        self.assertEqual(self.read("CoolerFan", 4), 0)

    def test_m42_cannot_drive_board_pins(self):
        command = 0x20086100
        self.write(command, 2048 | 1024, fmt="H")
        self.write(command, 255, 32)
        self.write(command, 99, 36)
        self.pins.clear()
        self.call("_Z8MCode_42P5GCode", command)
        self.assertFalse(self.pins)

    def test_fatal_stop_cancels_pending_park(self):
        self.job()
        parks = []
        self.stub("_ZN7Motion118moveToParkPositionEv", lambda *_: parks.append(True))
        self.call("_ZN6SDCard9stopPrintEb", "sd", 1)
        self.write("_ZN7Printer10failedModeE", 1, fmt="B")
        self.call("_ZN6SDCard17printFullyStoppedEv", "sd")
        self.assertFalse(parks)

    def test_failed_homing_stops_without_extra_z_lift(self):
        for axis, cmd in ((0, "G28 X0"), (1, "G28 Y0"), (2, "G28 Z0")):
            with self.subTest(cmd=cmd):
                self.setUp()
                self.heat()
                self.stub("_ZN3GUI6updateEv")
                moves = []
                self.stub(
                    "_ZN7Motion122moveRelativeByOfficialEPffb",
                    lambda p, *_: (
                        moves.append(struct.unpack("<4f", self.cpu.mem_read(p, 16))),
                        1,
                    )[1],
                )
                self.stub("_ZN7Motion117waitForEndOfMovesEv")
                self.stub("_ZN8Commands22waitUntilEndOfAllMovesEv")
                self.gcode(cmd)
                self.assertEqual(len(moves), 1, moves)
                self.assertLess(moves[0][axis], 0)
                self.assertTrue(self.read("_ZN7Printer10failedModeE", fmt="B"))
                self.assertEqual(self.read("_ZN7Motion19axesHomedE"), 0)
                self.assertEqual(self.read("PWMExtruder1", 4), 0)

    def test_park_position_does_not_issue_spurious_printer_move(self):
        self.write("_ZN7Motion19axesHomedE", 7)
        self.cpu.mem_write(
            self.addr("_ZN7Motion111tmpPositionE"),
            struct.pack("<4f", 77.0, 88.0, 99.0, 0.0),
        )
        official, printer = [], []
        self.stub(
            "_ZN7Motion114moveByOfficialEPffb",
            lambda p, *_: (
                official.append(struct.unpack("<4f", self.cpu.mem_read(p, 16))),
                1,
            )[1],
        )
        self.stub(
            "_ZN7Motion113moveByPrinterEPffb",
            lambda p, *_: (
                printer.append(struct.unpack("<4f", self.cpu.mem_read(p, 16))),
                1,
            )[1],
        )
        self.call("_ZN7Motion118moveToParkPositionEv")
        self.assertFalse(printer, printer)
        self.assertEqual(len(official), 2, official)
        self.assertEqual(official[0][2], 5.0)
        self.assertEqual(official[1][:2], (0.0, 200.0))

    def test_m402_on_empty_memory_stack_does_not_move(self):
        self.write("_ZN7Motion19axesHomedE", 7)
        self.gcode("G1 X25 Y20 Z4 F1000")
        moves = []
        self.stub(
            "_ZN7Motion114moveByOfficialEPffb",
            lambda p, *_: (
                moves.append(struct.unpack("<4f", self.cpu.mem_read(p, 16))),
                1,
            )[1],
        )
        self.gcode("M402")
        self.assertFalse(moves, moves)

    def test_sd_pause_resume_and_stop_are_isolated_from_m401_stack(self):
        self.job()
        self.stub("_ZN3GUI6updateEv")
        self.write("_ZN7Motion19axesHomedE", 7)
        moves = []
        self.stub(
            "_ZN7Motion114moveByOfficialEPffb",
            lambda p, *_: (
                moves.append(struct.unpack("<4f", self.cpu.mem_read(p, 16))),
                1,
            )[1],
        )
        self.stub("_ZN7Motion113moveByPrinterEPffb", lambda *_: 1)
        for sym in (
            "_ZN7Printer10moveToRealEfffffb",
            "_ZN8Commands24waitUntilEndOfAllBuffersEv",
            "_ZN8Commands22waitUntilEndOfAllMovesEv",
            "_ZN7Motion117waitForEndOfMovesEv",
        ):
            self.stub(sym)
        # Fill the 2-entry M401 stack before pausing.
        for x in (0.0, 10.0):
            self.write("_ZN7Motion115currentPositionE", x, fmt="f")
            self.gcode("M401")
        self.write("_ZN7Motion115currentPositionE", 110.0, fmt="f")
        self.call("_ZN6SDCard10pausePrintEb", "sd", 1)
        self.call("_ZN6SDCard16printFullyPausedEv", "sd")
        self.assertEqual(self.read("_ZN7Motion19memoryPosE"), 2)
        moves.clear()
        self.call("_ZN6SDCard13continuePrintEv", "sd")
        self.assertEqual(self.read("_ZN7Motion19memoryPosE"), 2)
        self.assertEqual(moves[0][0], 110.0)
        # Pausing and then stopping must not leak a memory stack slot.
        self.call("_ZN6SDCard10pausePrintEb", "sd", 1)
        self.call("_ZN6SDCard16printFullyPausedEv", "sd")
        self.call("_ZN6SDCard9stopPrintEb", "sd", 0)
        self.call("_ZN6SDCard17printFullyStoppedEv", "sd")
        self.assertEqual(self.read("_ZN7Motion19memoryPosE"), 2)

    def test_emergency_stop_halts_queued_moves_and_allows_recovery(self):
        pins = self.capture_motor_pins()
        coords = 0x20086100
        self.cpu.mem_write(coords, struct.pack("<4f", 5.0, 0.0, 0.0, 0.0))
        self.call("_ZN7Motion122moveRelativeByOfficialEPffb", coords, 0x41A00000, 0)
        self.call("_ZN7Motion113emergencyStopEv")
        self.assertEqual(self.read("_ZN7Motion16lengthE", fmt="b"), 0)
        self.assertEqual(self.read("_ZN7Motion117lengthUnprocessedE", fmt="b"), 0)
        self.assertEqual(self.read("_ZN7Motion17processE", fmt="b"), 0)
        self.assertEqual(self.read("_ZN7Motion117intLengthBufferedE", fmt="i"), 0)
        pins.clear()
        for _ in range(400):
            self.call("_ZN7Motion25timerEv")
            for _ in range(40):
                self.call("_ZN7Motion35timerEv")
        self.assertEqual(self.read("_ZN7Motion16lengthE", fmt="b"), 0)
        self.assertEqual(pins[0x400E1430, 1 << 5], 0)
        # After clearing fault state, fresh moves must still plan and drain cleanly.
        self.write("_ZN7Motion19axesHomedE", 7)
        self.move([1, 0, 0, 0])
        self.assertEqual(pins[0x400E1430, 1 << 5], 80)

    def test_heater_runaway_stays_off_during_fatal_stop_wait(self):
        self.stub("_ZN3GUI6updateEv")
        self.stub("_ZN8Commands17printTemperaturesEv")
        self.heat()
        self.heat(bed=True)
        self.write("_ZN7Motion19axesHomedE", 7)
        coords = 0x20086100
        self.cpu.mem_write(coords, struct.pack("<4f", 5.0, 0.0, 0.0, 0.0))
        self.call("_ZN7Motion122moveRelativeByOfficialEPffb", coords, 0x41A00000, 0)
        seen_pwm = []

        def tick(cpu, address, size, data):
            self.now += 100
            self.write("executePeriodical", 1, fmt="B")
            seen_pwm.append(
                (self.read("PWMExtruder1", 4, "B"), self.read("PWMBed1", 4, "B"))
            )
            if len(seen_pwm) >= 5:
                self.write("_ZN7Motion16lengthE", 0, fmt="b")
                self.write("_ZN7Motion26lengthE", 0, fmt="b")
                self.write("_ZN7Motion36lengthE", 0, fmt="b")

        handler = self.addr("_ZN8Commands25checkForPeriodicalActionsEb") & ~1
        self.cpu.hook_add(UC_HOOK_CODE, tick, begin=handler, end=handler)
        self.now += 20100
        self.call("_ZN11HeatManager6updateEv", "HeaterExtruder1")
        self.assertGreaterEqual(len(seen_pwm), 5)
        self.assertTrue(all(h == 0 and b == 0 for h, b in seen_pwm), seen_pwm)
        self.assertEqual(self.read("HeaterExtruder1", 8, "f"), 0.0)
        self.assertEqual(self.read("HeatedBed1", 8, "f"), 0.0)
        self.assertNotEqual(self.read("HeaterExtruder1", 4, "B"), 0)

    def test_fatal_error_disables_motors_even_after_prior_idle_kill(self):
        self.stub("_ZN3GUI6updateEv")
        self.stub("_ZN8Commands17printTemperaturesEv")
        self.call("_ZN7Printer4killEhb", 0, 1)
        self.assertTrue(self.read("_ZN7Printer5flag0E", fmt="B") & 1)
        self.call("_ZN11PrinterType12enableMotorsEl", 1)
        self.assertFalse(self.read("_ZN7Printer5flag0E", fmt="B") & 1)
        msg = 0x20086100
        self.cpu.mem_write(msg, b"Homing failed\0")
        self.call("_ZN5GCode10fatalErrorEPKch", msg, 3)
        self.assertTrue(self.read("_ZN7Printer5flag0E", fmt="B") & 1)

    def capture_lcd_bus(self):
        state = {"piob": 0, "pioc": 0, "oer_b": 0, "oer_c": 0, "rw_high": False}
        writes = []

        def on_write(cpu, access, address, size, value, data):
            if address == 0x400E1010:
                state["oer_b"] |= value
            elif address == 0x400E1030:
                state["piob"] |= value
            elif address == 0x400E1034:
                was_e = bool(state["piob"] & (1 << 24))
                state["piob"] &= ~value
                if was_e and (value & (1 << 24)):
                    if state["pioc"] & (1 << 18):
                        state["rw_high"] = True
                    rs = 1 if (state["pioc"] & (1 << 22)) else 0
                    byte = (state["pioc"] >> 2) & 0xFF
                    writes.append((rs, byte))
            elif address == 0x400E1210:
                state["oer_c"] |= value
            elif address == 0x400E1230:
                state["pioc"] |= value
            elif address == 0x400E1234:
                state["pioc"] &= ~value

        self.cpu.hook_add(
            UC_HOOK_MEM_WRITE, on_write, begin=0x400E1010, end=0x400E1238
        )
        return state, writes

    def test_lcd_winstar_8bit_init_and_16x4_offsets(self):
        state, writes = self.capture_lcd_bus()
        # Winstar WH1604A needs 500 ms (5 x 100 ms ticks) before init.
        for _ in range(4):
            self.call("_ZN3GUI11processInitEv")
        self.assertEqual(writes, [])
        self.call("_ZN3GUI11processInitEv")
        output_pins = {pin for pin, mode in self.pins if mode == 1}
        self.assertTrue({45, 78, 8, 99, 34, 35, 36, 37, 38, 39, 40, 41} <= output_pins)
        self.assertFalse(state["pioc"] & (1 << 18))  # RW held LOW
        self.assertFalse(state["rw_high"])
        self.assertTrue(state["piob"] & (1 << 23))  # Backlight ON
        cmds = [b for rs, b in writes[:6] if rs == 0]
        self.assertEqual(cmds, [0x38, 0x38, 0x38, 0x0C, 0x01, 0x06])

        # Verify 16x4 DDRAM line offsets and 16-column row width.
        writes.clear()
        buf = 0x20086100
        self.cpu.mem_write(buf, b"0123456789ABCDEFGHIJ\0")
        for row, expected_cmd in enumerate((0x80, 0xC0, 0x90, 0xD0)):
            writes.clear()
            self.call("_Z8printRowhPc", row, buf)
            self.assertEqual(writes[0], (0, expected_cmd))
            chars = bytes(b for rs, b in writes[1:] if rs == 1)
            self.assertEqual(chars, b"0123456789ABCDEF")

    def test_lcd_16col_warning_scroll_and_start_screen(self):
        rows = {}

        def capture(row, buf, _):
            rows[row] = bytes(self.cpu.mem_read(buf, 24)).split(b"\0")[0]

        self.stub("_Z8printRowhPc", capture)
        self.stub("_Z16printRowCenteredhPc", lambda row, buf, _: rows.__setitem__(("c", row), bytes(self.cpu.mem_read(buf, 24)).split(b"\0")[0]))
        ptr = 0x20086100
        # 18 chars (> 16 cols, <= 20 cols): must scroll via printRow, not center/clip.
        self.cpu.mem_write(ptr, b"Bed sensor stalled\0")
        for fn in (
            "_Z13warningScreen9GUIActionPv",
            "_Z11errorScreen9GUIActionPv",
            "_Z10infoScreen9GUIActionPv",
        ):
            rows.clear()
            self.call(fn, 1, ptr)
            self.assertIn(1, rows, fn)
            self.assertNotIn(("c", 1), rows, fn)

        # Start screen rows 0 and 1 must fit cleanly inside 16 columns.
        rows.clear()
        self.write("HeaterExtruder1", 200.0, 8, "f")
        self.write("HeaterExtruder1", 195.0, 12, "f")
        self.write("HeatedBed1", 90.0, 8, "f")
        self.write("HeatedBed1", 88.0, 12, "f")
        self.write("_ZN7Motion19axesHomedE", 7)
        self.call("_Z11startScreen9GUIActionPv", 1, 0)
        self.assertLessEqual(len(rows[0]), 16, rows[0])
        self.assertIn(b"Z", rows[0], rows[0])
        self.assertLessEqual(len(rows[1]), 16, rows[1])
        self.assertIn(b"FR", rows[1], rows[1])

    def test_heater_pid_defaults_and_1s_sample_time(self):
        # sampleTime offset in HeatManager: check via derived gains (dt = 1.0 s)
        self.assertEqual(self.read("HeaterExtruder1", 116, "f"), 14.0)
        self.assertAlmostEqual(self.read("HeaterExtruder1", 120, "f"), 0.6, places=5)
        self.assertEqual(self.read("HeaterExtruder1", 124, "f"), 24.0)
        self.assertAlmostEqual(self.read("HeaterExtruder1", 144, "f"), 0.6, places=5)
        self.assertAlmostEqual(self.read("HeaterExtruder1", 148, "f"), 24.0, places=5)
        self.assertEqual(self.read("HeatedBed1", 116, "f"), 40.0)
        self.assertEqual(self.read("HeatedBed1", 120, "f"), 1.0)
        self.assertEqual(self.read("HeatedBed1", 124, "f"), 50.0)
        self.assertAlmostEqual(self.read("HeatedBed1", 144, "f"), 1.0, places=5)
        self.assertAlmostEqual(self.read("HeatedBed1", 148, "f"), 50.0, places=5)
        self.assertEqual(self.snapshot()[0], 23)

    def test_menu_values_scroll_on_16col_display(self):
        seen = []

        def capture(row, buf, _):
            seen.append(bytes(self.cpu.mem_read(buf, 41)).split(b"\0")[0])

        self.stub("_Z8printRowhPc", capture)
        label = 0x20086100
        action_ptr = 0x20086140
        self.cpu.mem_write(label, b"Resolution  :\0")
        self.write("_ZN3GUI5levelE", 0)
        self.write("_ZN3GUI6topRowE", 0)
        self.write("_ZN3GUI9cursorRowE", 0)
        self.write("_ZN3GUI15textIsScrollingE", 0, fmt="B")
        val_bits = struct.unpack("<I", struct.pack("<f", 2560.0))[0]
        # menuFloatP signature: (GUIAction& action, PGM_P text, float val, int prec, cb, cData, tp)
        # On Cortex-M3 soft-fp: r0=action_ptr, r1=label, r2=val_bits, r3=2, stack=[cb, cData, tp]
        for _ in range(10):
            self.write(action_ptr, 1, fmt="B")  # GUIAction::DRAW
            self.call("_ZN3GUI9menuStartE9GUIAction", 1)
            cpu = self.cpu
            sp = 0x20087FE0
            cpu.mem_write(sp, struct.pack("<III", 0, 0, 3))
            cpu.reg_write(UC_ARM_REG_SP, sp)
            cpu.reg_write(UC_ARM_REG_LR, RETURN | 1)
            cpu.reg_write(UC_ARM_REG_R0, action_ptr)
            cpu.reg_write(UC_ARM_REG_R1, label)
            cpu.reg_write(UC_ARM_REG_R2, val_bits)
            cpu.reg_write(UC_ARM_REG_R3, 2)
            cpu.emu_start(
                self.addr(
                    "_ZN3GUI10menuFloatPER9GUIActionPKcfiPFvS0_PvES4_11GUIPageType"
                )
                | 1,
                RETURN,
                count=200000,
            )
        self.assertTrue(self.read("_ZN3GUI15textIsScrollingE", fmt="B"))
        self.assertTrue(any(b"2560.00" in s[:16] for s in seen), seen)

    def test_scroll_selected_text_has_no_oob_read(self):
        from unicorn import UC_HOOK_MEM_READ

        buf_addr = self.addr("_ZN3GUI3bufE")
        buf_pos_addr = self.addr("_ZN3GUI6bufPosE")
        oob_reads = []
        self.cpu.hook_add(
            UC_HOOK_MEM_READ,
            lambda cpu, access, address, size, value, data: (
                oob_reads.append(address)
                if not (buf_pos_addr <= address < buf_pos_addr + 4)
                else None
            ),
            begin=buf_addr + 41,
            end=buf_addr + 82,
        )
        self.stub("_Z8printRowhPc")
        self.cpu.mem_write(buf_addr, b">" + b"A" * 39 + b"\0")
        self.write("_ZN3GUI6bufPosE", 40, fmt="b")
        self.write("_ZN3GUI15textIsScrollingE", 1, fmt="B")
        row_ptr = 0x20086100
        for _ in range(8):
            self.write(row_ptr, 0)
            self.call("_ZL18scrollSelectedTextPi", row_ptr)
        self.assertEqual(oob_reads, [])

    def test_start_screen_row2_fits_16_columns_when_motors_off(self):
        rows = {}

        def capture(row, buf, _):
            rows[row] = bytes(self.cpu.mem_read(buf, 32)).split(b"\0")[0]

        self.stub("_Z8printRowhPc", capture)
        self.write("_ZN7Printer5flag0E", 1, fmt="B")  # all steppers disabled
        self.call("_Z11startScreen9GUIActionPv", 1, 0)
        row2 = rows[2].rstrip()
        self.assertLessEqual(len(row2), 16, row2)
        self.assertIn(b"100%", row2, row2)

    def test_init_variant_and_analog_start_safe_gpio(self):
        pio_writes = {}

        def record(cpu, access, address, size, value, data):
            pio_writes[address] = pio_writes.get(address, 0) | value

        self.cpu.hook_add(
            UC_HOOK_MEM_WRITE, record, begin=0x400E0E00, end=0x400E1600
        )
        self.call("initVariant")
        # PIOA (0x400E0E00): PA12|PA13 heaters LOW, PA0 Y-enable HIGH
        self.assertEqual(pio_writes.get(0x400E0E00, 0) & ((1 << 12) | (1 << 13) | 1), (1 << 12) | (1 << 13) | 1)
        self.assertEqual(pio_writes.get(0x400E0E34, 0) & ((1 << 12) | (1 << 13)), (1 << 12) | (1 << 13))
        self.assertTrue(pio_writes.get(0x400E0E30, 0) & 1)
        # PIOB (0x400E1000): PB15 beeper LOW, PB5|PB8 Z/E enables HIGH, PB20|PB21 AD13/AD14 input + PUDR
        self.assertTrue(pio_writes.get(0x400E1034, 0) & (1 << 15))
        self.assertEqual(pio_writes.get(0x400E1030, 0) & ((1 << 5) | (1 << 8)), (1 << 5) | (1 << 8))
        self.assertEqual(pio_writes.get(0x400E1014, 0) & ((1 << 20) | (1 << 21)), (1 << 20) | (1 << 21))
        self.assertEqual(pio_writes.get(0x400E1060, 0) & ((1 << 20) | (1 << 21)), (1 << 20) | (1 << 21))
        # PIOD (0x400E1400): PD4|PD5 X dir/step LOW, PD6 X-enable HIGH
        self.assertEqual(pio_writes.get(0x400E1434, 0) & ((1 << 4) | (1 << 5)), (1 << 4) | (1 << 5))
        self.assertTrue(pio_writes.get(0x400E1430, 0) & (1 << 6))

        # HAL::analogStart() must independently configure PB20|PB21 as pull-up-free inputs.
        pio_writes.clear()
        self.call("_ZN3HAL11analogStartEv")
        self.assertEqual(pio_writes.get(0x400E1014, 0) & ((1 << 20) | (1 << 21)), (1 << 20) | (1 << 21))
        self.assertEqual(pio_writes.get(0x400E1060, 0) & ((1 << 20) | (1 << 21)), (1 << 20) | (1 << 21))

    def test_small_segment_yank_reduces_join_speed(self):
        a, b = 0x20086100, 0x20086200
        self.cpu.mem_write(a, b"\0" * 128)
        self.cpu.mem_write(b, b"\0" * 128)
        # Move A: +X, 0.2 mm (< SMALL_SEGMENT_SIZE 0.4), feedrate 100 mm/s
        self.write(a, 1, 16)
        self.write(a, 100.0, 40, "f")
        self.write(a, 100.0, 72, "f")
        self.write(a, 0.2, 104, "f")
        # Move B: +Y, 10.0 mm, feedrate 100 mm/s
        self.write(b, 2, 16)
        self.write(b, 100.0, 44, "f")
        self.write(b, 100.0, 72, "f")
        self.write(b, 10.0, 104, "f")
        self.call("_ZN13Motion1Buffer21calculateMaxJoinSpeedERS_", a, b)
        join_speed = self.read(a, 92, "f")
        # With length = 0.2 < 0.4, yankFactor = (0.4/0.2)^2 = 4 -> join speed must be reduced (< 10 mm/s).
        self.assertAlmostEqual(join_speed, 2.5, places=3)

        # Zero-length segment must not produce NaN or Inf.
        self.write(a, 0.0, 104, "f")
        self.call("_ZN13Motion1Buffer21calculateMaxJoinSpeedERS_", a, b)
        zero_join = self.read(a, 92, "f")
        self.assertTrue(0.0 <= zero_join <= 100.0, zero_join)


class Card:
    """Reply to SdFat initialization and reads of a FAT16 volume."""

    def __init__(self):
        self.reads = []
        self.selected = False
        self.cmd = bytearray()
        self.reply = deque()
        self.mosi = self.incoming = self.bits = 0
        self.outgoing = 255
        # One reserved sector, two 64-sector FATs, 512 directory entries.
        self.boot = bytearray(512)
        struct.pack_into("<HBHBHHBH", self.boot, 11, 512, 1, 1, 2, 512, 16384, 248, 64)
        self.boot[510:] = b"\x55\xaa"
        mbr = bytearray(512)
        mbr[450] = 6  # FAT16 partition at sector 1
        struct.pack_into("<II", mbr, 454, 1, 16384)
        mbr[510:] = b"\x55\xaa"
        self.sectors = {0: mbr, 1: self.boot}

    def select(self, pin, high, unused):
        if pin == 55:
            self.selected = not high
            self.cmd.clear()
            self.reply.clear()

    def write(self, cpu, access, address, size, value, data):
        # PIOA set / clear, sampled on rising PA19. PA20 MOSI, PA21 MISO.
        high = address == SET
        if value & (1 << 20):
            self.mosi = high
        if not (high and value & (1 << 19) and self.selected):
            return
        if self.bits == 0:
            self.outgoing = self.reply.popleft() if self.reply else 255
        bit = (self.outgoing >> (7 - self.bits)) & 1
        cpu.mem_write(INPUT, struct.pack("<I", bit << 21))
        self.incoming = (self.incoming << 1) | self.mosi
        self.bits += 1
        if self.bits == 8:
            self.accept(self.incoming)
            self.bits = self.incoming = 0

    def accept(self, byte):
        if not self.cmd and byte & 0xC0 != 0x40:
            return
        self.cmd.append(byte)
        if len(self.cmd) == 6:
            cmd = self.cmd[0] & 0x3F
            sector = int.from_bytes(self.cmd[1:5], "big")
            self.cmd.clear()
            self.reply.append(255)
            if cmd in (
                17,
                18,
            ):  # Single block or one-block cluster in a multi-block read
                self.reads.append(sector)
                self.reply.extend([0, 0xFE])
                self.reply.extend(self.sectors.get(sector, bytes(512)))
                self.reply.extend([255, 255])
            else:
                # SDHC identification, application command and ready responses.
                responses = {
                    0: [1],
                    8: [1, 0, 0, 1, 0xAA],
                    12: [0],
                    55: [1],
                    41: [0],
                    58: [0, 0xC0, 0, 0, 0],
                }
                self.reply.extend(responses[cmd])


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: uv run tests/davinci.py path/to/firmware.elf")
    IMAGE = Path(sys.argv.pop(1))
    unittest.main()
