// Re-included by the IO generator for declaration, definition and dispatch.
ENDSTOP_NONE(endstopNone)
IO_OUTPUT(XStep, ORIG_X_STEP_PIN)
IO_OUTPUT_INVERTED(XDir, ORIG_X_DIR_PIN)
IO_OUTPUT_INVERTED(XEnable, ORIG_X_ENABLE_PIN)
IO_OUTPUT(YStep, ORIG_Y_STEP_PIN)
IO_OUTPUT(YDir, ORIG_Y_DIR_PIN)
IO_OUTPUT_INVERTED(YEnable, ORIG_Y_ENABLE_PIN)
IO_OUTPUT(ZStep, ORIG_Z_STEP_PIN)
IO_OUTPUT_INVERTED(ZDir, ORIG_Z_DIR_PIN)
IO_OUTPUT_INVERTED(ZEnable, ORIG_Z_ENABLE_PIN)
IO_OUTPUT(EStep, ORIG_E0_STEP_PIN)
IO_OUTPUT(EDir, ORIG_E0_DIR_PIN)
IO_OUTPUT_INVERTED(EEnable, ORIG_E0_ENABLE_PIN)
STEPPER_SIMPLE(XMotor, XStep, XDir, XEnable, endstopNone, endstopNone)
STEPPER_SIMPLE(YMotor, YStep, YDir, YEnable, endstopNone, endstopNone)
STEPPER_SIMPLE(ZMotor, ZStep, ZDir, ZEnable, endstopNone, endstopNone)
STEPPER_SIMPLE(E1Motor, EStep, EDir, EEnable, endstopNone, endstopNone)

IO_INPUT(XSwitch, ORIG_X_MIN_PIN)
IO_INPUT(YSwitch, ORIG_Y_MIN_PIN)
IO_INPUT(ZSwitch, ORIG_Z_MIN_PIN)
ENDSTOP_SWITCH(endstopXMin, XSwitch)
ENDSTOP_SWITCH(endstopYMin, YSwitch)
ENDSTOP_SWITCH(endstopZMin, ZSwitch)
ENDSTOP_NONE(endstopXMax)
ENDSTOP_NONE(endstopYMax)
ENDSTOP_NONE(endstopZMax)

IO_INPUT_INVERTED_PULLUP(ControllerClick, UI_ENCODER_CLICK)
IO_INPUT_INVERTED_PULLUP(ControllerBack, UI_BACK_PIN)
IO_INPUT_INVERTED_PULLUP(ControllerNext, 10)
IO_INPUT_INVERTED_PULLUP(ControllerPrevious, 44)
IO_INPUT_INVERTED_PULLUP(ControllerRight, 72)
IO_INPUT_INVERTED_PULLUP(ControllerHome, 77)
IO_INPUT_DUMMY(ControllerReset, false)
IO_INPUT_DUMMY(ControllerEncA, false)
IO_INPUT_DUMMY(ControllerEncB, false)
IO_OUTPUT(IOBeeperMain, BEEPER_PIN)
BEEPER_SOURCE_IO(MainBeeper, IOBeeperMain)

#include "thermistors.h"
IO_ANALOG_INPUT(IOAnalogExt1, TEMP_0_PIN, 5)
IO_ANALOG_INPUT(IOAnalogBed1, TEMP_1_PIN, 5)
#if IO_TARGET == IO_TARGET_INIT
// The generic 2048 placeholder looks like a valid cold thermistor. Inhibit
// heat until the PWM interrupt completes its first averaged conversion.
IOAnalogExt1.value = 0;
IOAnalogBed1.value = 0;
#endif
IO_TEMP_TABLE_NTC(ExtTable, DAVINCI_HOTEND)
IO_TEMP_TABLE_NTC(BedTable, DAVINCI_BED)
IO_TEMPERATURE_TABLE(TempExt1, IOAnalogExt1, ExtTable)
IO_TEMPERATURE_TABLE(TempBed1, IOAnalogBed1, BedTable)
IO_OUTPUT(IOHotend, HEATER_0_PIN)
IO_OUTPUT(IOBed, HEATER_1_PIN)
IO_OUTPUT(IOCooler, ORIG_FAN_PIN)
IO_PWM_SOFTWARE(PWMExtruder1, IOHotend, 1)
IO_PWM_SOFTWARE(PWMBed1, IOBed, 1)
IO_PWM_SOFTWARE(CoolerFan, IOCooler, 0)
// 1 s PID sample period avoids amplifying 12-bit ADC quantization noise on D.
// Conservative starting PID values; run M303 on hardware to tune each heater.
HEAT_MANAGER_PID(HeatedBed1, 'B', 0, TempBed1, PWMBed1, 130, 255, 1000, 10,
                 DAVINCI_BED_TIMEOUT_MS, 40.0, 1.0, 50.0, 40, 255, false)
HEAT_MANAGER_PID(HeaterExtruder1, 'E', 0, TempExt1, PWMExtruder1, 270, 255,
                 1000, 20, DAVINCI_HOTEND_TIMEOUT_MS, 14.0, 0.6, 24.0, 40, 230, false)
COOLER_MANAGER_HEATER(ExtruderCooler, HeaterExtruder1, CoolerFan, 50, 51, 255, 255)
// Start without pressure advance. Use M900 to tune the actual extruder.
TOOL_EXTRUDER(ToolExtruder1, 0, 0, 0, HeaterExtruder1, E1Motor,
              DAVINCI_FILAMENT_DIAMETER, DAVINCI_E_STEPS, DAVINCI_E_YANK,
              DAVINCI_E_MAX_SPEED, DAVINCI_E_ACCELERATION, 0, "", "", nullptr)
