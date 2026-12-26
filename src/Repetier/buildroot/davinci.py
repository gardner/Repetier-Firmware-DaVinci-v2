"""Extend only this environment's Due variant. Never patch the installed core."""

from pathlib import Path
import shutil

Import("env")

core = Path(env.PioPlatform().get_package_dir("framework-arduino-sam"))
variants = Path(env.subst("$BUILD_DIR")) / "variants"
dest = variants / "arduino_due_x"
shutil.copytree(core / "variants" / dest.name, dest, dirs_exist_ok=True)
env.BoardConfig().update("build.variants_dir", str(variants))

# Arduino SAM 1.6.12 has entries 0..91, but storage for only 79 GPIO states.
# Preserve the standard startup loop so it never writes to composite pins.
cpp = dest / "variant.cpp"
header = dest / "variant.h"
code = cpp.read_text()
pins = header.read_text()
count_define = "PINS_COUNT           (79u)"
if (
    code.count("  // END\n") != 1
    or "i < PINS_COUNT" not in code
    or pins.count(count_define) != 1
):
    raise RuntimeError("Unexpected Arduino Due variant")
extra = "".join(
    "  { PIOB, PIO_PB%d, ID_PIOB, PIO_INPUT, PIO_DEFAULT, PIN_ATTR_DIGITAL, "
    "NO_ADC, NO_ADC, NOT_ON_PWM, NOT_ON_TIMER },\n" % bit
    for bit in (3, 4, 5, 6, 7, 8, 9, 24)
)
cpp.write_text(
    code.replace("  // END\n", extra + "  // END\n").replace(
        "i < PINS_COUNT", "i < 79u"
    )
)
header.write_text(pins.replace(count_define, "PINS_COUNT           (100u)"))
