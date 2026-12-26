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
    if (period < 1000 || period > maxPeriod || !between(field<float>(h, 9), 1, 30))
        return false;
    // Three PID coefficients followed by the integrator limits.
    for (unsigned offset = 25; offset <= 33; offset += 4) {
        if (!between(field<float>(h, offset), 0, 10000))
            return false;
    }
    float lower = field<float>(h, 37);
    return between(lower, 0, 255) && between(field<float>(h, 41), lower, 255);
}
} // namespace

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
    if (sum != bytes[EPR_INTEGRITY_BYTE] || field<int32_t>(data, EPR_BAUDRATE) != BAUDRATE)
        return false;
    return validCalibration(data);
}

bool HAL::validCalibration(const char* data) {
    const float minimum[] = {X_MIN_POS, Y_MIN_POS, Z_MIN_POS};
    const float maximum[] = {X_MIN_POS + X_MAX_LENGTH, Y_MIN_POS + Y_MAX_LENGTH, Z_MIN_POS + Z_MAX_LENGTH};
    for (int i = 0; i < 3; ++i) {
        const char* axis = data + Motion1::eprStart + i * EPR_M1_AXIS_STRIDE;
        const float steps = i == Z_AXIS ? ZAXIS_STEPS_PER_MM : XAXIS_STEPS_PER_MM;
        const float speed = i == Z_AXIS ? MAX_FEEDRATE_Z : MAX_FEEDRATE_X;
        if (!between(field<float>(axis, EPR_M1_RESOLUTION), steps * 0.8f, steps * 1.2f) ||
            !between(field<float>(axis, EPR_M1_MAX_FEEDRATE), 0.1f, speed) ||
            !between(field<float>(axis, EPR_M1_HOMING_FEEDRATE), 0.1f, speed) ||
            !between(field<float>(axis, EPR_M1_MAX_ACCELERATION), 1, 2000) ||
            !between(field<float>(axis, EPR_M1_MAX_TRAVEL_ACCELERATION), 1, 2000) ||
            !between(field<float>(axis, EPR_M1_MOVE_FEEDRATE), 0.1f, speed) ||
            !between(field<float>(axis, EPR_M1_MAX_YANK), 0, speed) ||
            !between(field<float>(axis, EPR_M1_MIN_POS), minimum[i], 0) ||
            !between(field<float>(axis, EPR_M1_MAX_POS), 1, maximum[i]))
            return false;
    }
    unsigned extruder = ToolExtruder1.getEepromStart() + ToolExtruder1.Tool::eepromSize();
    return between(field<float>(data, extruder), 1, 1000) &&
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
