#ifdef DAVINCI_10
#include "Repetier.h"

namespace {
// Leave both stock and Repetier 1.x files alone, even on an explicit M500.
constexpr char settingsPath[] = "/davinci2.bin";
bool automaticWrites = false;
bool dirty = false;
millis_t lastChange = 0;

template <typename T>
T field(const char* data, unsigned offset) {
    T value;
    memcpy(&value, data + offset, sizeof(value));
    return value;
}

bool between(float value, float low, float high) {
    return value >= low && value <= high; // also rejects NaN and infinities
}

bool validHeater(const char* data, const HeatManager& heater, uint32_t maxPeriod) {
    const char* h = data + heater.settingsOffset();
    uint32_t period = field<uint32_t>(h, 5);
    if (period < 1000 || period > maxPeriod || !between(field<float>(h, 9), 1, 30) ||
        !between(field<float>(h, 13), 0, 20))
        return false;
    // Three PID coefficients followed by the integrator limits.
    for (unsigned offset = 25; offset <= 33; offset += 4) {
        if (!between(field<float>(h, offset), 0, 10000))
            return false;
    }
    float lower = field<float>(h, 37);
    return between(lower, 0, 255) && between(field<float>(h, 41), lower, 255);
}

// Match Tool::eepromHandle and ToolExtruder::eepromHandle. This single
// extruder is the machine's reference tool and has no XYZ displacement.
bool validExtruder(const char* data) {
    const char* tool = data + ToolExtruder1.getEepromStart();
    for (unsigned i = 0; i < 3; ++i) {
        if (field<float>(tool, i * sizeof(float)) != 0)
            return false;
    }
    const char* e = tool + ToolExtruder1.Tool::eepromSize();
    return HAL::validResolution(E_AXIS, field<float>(e, 0))
           && HAL::validYank(E_AXIS, field<float>(e, 4))
           && HAL::validFeedrate(E_AXIS, field<float>(e, 8))
           && HAL::validAcceleration(E_AXIS, field<float>(e, 12))
           && HAL::validAdvance(field<float>(e, 16))
           && HAL::validFilamentDiameter(field<float>(e, 20));
}

bool validRetraction(const char* motion) {
    return between(field<float>(motion, EPR_M1_RETRACT_LENGTH), 0, RETRACTION_LONG_LENGTH)
           && between(field<float>(motion, EPR_M1_RETRACT_LONG_LENGTH), 0, RETRACTION_LONG_LENGTH)
           && between(field<float>(motion, EPR_M1_RETRACT_SPEED), 0.1f, DAVINCI_E_MAX_SPEED)
           && between(field<float>(motion, EPR_M1_RETRACT_UNDO_SPEED), 0.1f, DAVINCI_E_MAX_SPEED)
           && between(field<float>(motion, EPR_M1_RETRACT_ZLIFT), 0, Z_MAX_LENGTH)
           && between(field<float>(motion, EPR_M1_RETRACT_UNDO_EXTRA_LENGTH), -RETRACTION_LENGTH, RETRACTION_LENGTH)
           && between(field<float>(motion, EPR_M1_RETRACT_UNDO_EXTRA_LONG_LENGTH), -RETRACTION_LONG_LENGTH, RETRACTION_LONG_LENGTH);
}
} // namespace

bool HAL::validResolution(fast8_t axis, float value) {
    switch (axis) {
    case X_AXIS:
    case Y_AXIS:
        return between(value, XAXIS_STEPS_PER_MM * 0.8f, XAXIS_STEPS_PER_MM * 1.2f);
    case Z_AXIS:
        return between(value, ZAXIS_STEPS_PER_MM * 0.8f, ZAXIS_STEPS_PER_MM * 1.2f);
    case E_AXIS:
        return between(value, DAVINCI_E_STEPS * 0.8f, DAVINCI_E_STEPS * 1.2f);
    default:
        return false;
    }
}

bool HAL::validFeedrate(fast8_t axis, float value) {
    switch (axis) {
    case X_AXIS:
    case Y_AXIS:
        return between(value, 0.1f, MAX_FEEDRATE_X);
    case Z_AXIS:
        return between(value, 0.1f, MAX_FEEDRATE_Z);
    case E_AXIS:
        return between(value, 0.1f, DAVINCI_E_MAX_SPEED);
    default:
        return false;
    }
}

bool HAL::validAcceleration(fast8_t axis, float value) {
    switch (axis) {
    case X_AXIS:
    case Y_AXIS:
    case Z_AXIS:
        return between(value, 1, 2000);
    case E_AXIS:
        return between(value, 1, DAVINCI_E_ACCELERATION);
    default:
        return false;
    }
}

bool HAL::validYank(fast8_t axis, float value) {
    switch (axis) {
    case X_AXIS:
    case Y_AXIS:
        return between(value, 0, MAX_FEEDRATE_X);
    case Z_AXIS:
        return between(value, 0, MAX_FEEDRATE_Z);
    case E_AXIS:
        return between(value, 0, DAVINCI_E_YANK);
    default:
        return false;
    }
}

bool HAL::validFilamentDiameter(float value) {
    return between(value, DAVINCI_FILAMENT_DIAMETER * 0.8f, DAVINCI_FILAMENT_DIAMETER * 1.2f);
}

bool HAL::validAdvance(float value) {
    return between(value, 0, 1000); // planner scales advance by 0.001
}

bool HAL::validEEPROM(const char* data) {
    const uint8_t* bytes = reinterpret_cast<const uint8_t*>(data);
    if (EEPROM::reservedEnd > EEPROM_BYTES ||
        bytes[EPR_MAGIC_BYTE] != EEPROM_MODE || bytes[EPR_VERSION] != EEPROM_PROTOCOL_VERSION ||
        bytes[EPR_VARIATION1] != EEPROM::variation1 || bytes[EPR_VARIATION2] != EEPROM::variation2)
        return false;
    uint8_t sum = 0;
    for (unsigned i = 0; i < EEPROM::reservedEnd; ++i) {
        if (i != EPR_INTEGRITY_BYTE)
            sum += bytes[i];
    }
    if (sum != bytes[EPR_INTEGRITY_BYTE])
        return false;
    return validCalibration(data);
}

bool HAL::validCalibration(const char* data) {
    if (field<int32_t>(data, EPR_BAUDRATE) != BAUDRATE)
        return false;
    const float minimum[] = {X_MIN_POS, Y_MIN_POS, Z_MIN_POS};
    const float maximum[] = {X_MIN_POS + X_MAX_LENGTH, Y_MIN_POS + Y_MAX_LENGTH, Z_MIN_POS + Z_MAX_LENGTH};
    const float backoff[] = {ENDSTOP_X_BACK_MOVE, ENDSTOP_Y_BACK_MOVE, ENDSTOP_Z_BACK_MOVE};
    const float homeSpeed[] = {HOMING_FEEDRATE_X, HOMING_FEEDRATE_Y, HOMING_FEEDRATE_Z};
    const unsigned park[] = {EPR_M1_PARK_X, EPR_M1_PARK_Y, EPR_M1_PARK_Z};
    const char* motion = data + Motion1::eprStart;
    // updateRotMinMax() uses the stored transform even with leveling off.
    // This profile has no probe or leveling method, so only identity is valid.
    for (unsigned i = 0; i < 9; ++i) {
        const float expected = i % 4 == 0 ? 1.0f : 0.0f;
        if (field<float>(motion, EPR_M1_AUTOLEVEL_MATRIX + i * sizeof(float)) != expected)
            return false;
    }
    for (int i = 0; i < 3; ++i) {
        const char* axis = motion + i * EPR_M1_AXIS_STRIDE;
        const float low = field<float>(axis, EPR_M1_MIN_POS);
        const float high = field<float>(axis, EPR_M1_MAX_POS);
        if (!validResolution(i, field<float>(axis, EPR_M1_RESOLUTION)) ||
            !validFeedrate(i, field<float>(axis, EPR_M1_MAX_FEEDRATE)) ||
            !between(field<float>(axis, EPR_M1_HOMING_FEEDRATE), 0.1f, homeSpeed[i]) ||
            !validAcceleration(i, field<float>(axis, EPR_M1_MAX_ACCELERATION)) ||
            !validAcceleration(i, field<float>(axis, EPR_M1_MAX_TRAVEL_ACCELERATION)) ||
            !validFeedrate(i, field<float>(axis, EPR_M1_MOVE_FEEDRATE)) ||
            !validYank(i, field<float>(axis, EPR_M1_MAX_YANK)) ||
            !between(low, minimum[i], 0) || !between(high, 1, maximum[i]) ||
            !between(field<float>(axis, EPR_M1_ENDSTOP_DISTANCE), 0, RMath::min(backoff[i], high - low)) ||
            !between(field<float>(motion, park[i]), low, high))
            return false;
    }
    return validExtruder(data) && validRetraction(motion) &&
           validHeater(data, HeaterExtruder1, DAVINCI_HOTEND_TIMEOUT_MS) &&
           validHeater(data, HeatedBed1, DAVINCI_BED_TIMEOUT_MS);
}

void HAL::detachEEPROM() {
    automaticWrites = false;
}

void HAL::importEEPROM() {
    detachEEPROM();
    sd_file_t file;
    if (sd.state != SDState::SD_MOUNTED || !file.open(settingsPath, O_READ))
        return;
    char candidate[EEPROM_BYTES + 1];
    int count = file.read(candidate, sizeof(candidate));
    if (!file.close() || count != EEPROM_BYTES || !validEEPROM(candidate)) {
        Com::printErrorFLN(PSTR("Rejected da Vinci settings"));
        return;
    }
    memcpy(virtualEeprom, candidate, EEPROM_BYTES);
    dirty = false;
    automaticWrites = true;
}

void HAL::markEEPROMDirty() {
    dirty = true;
    lastChange = HAL::timeInMilliseconds();
}

void HAL::syncEEPROM() {
    if (dirty && automaticWrites && HAL::timeInMilliseconds() - lastChange >= 15000UL)
        saveEEPROM();
}

bool HAL::saveEEPROM() {
    if (!validEEPROM(virtualEeprom)) {
        detachEEPROM();
        Com::printErrorFLN(PSTR("Invalid settings"));
        GUI::setStatusP(PSTR("Invalid settings"), GUIStatusLevel::ERROR);
        return false;
    }
    automaticWrites = sd.state >= SDState::SD_MOUNTED;
    sd_file_t file;
    if (automaticWrites && file.open(settingsPath, O_WRITE | O_CREAT | O_TRUNC | O_SYNC)) {
        bool written = file.write(virtualEeprom, EEPROM_BYTES) == EEPROM_BYTES;
        if (file.close() && written) {
            dirty = false;
            return true;
        }
    }
    markEEPROMDirty();
    Com::printErrorFLN(PSTR("Settings not saved to SD"));
    GUI::setStatusP(PSTR("SD save failed"), GUIStatusLevel::ERROR);
    return false;
}
#endif
