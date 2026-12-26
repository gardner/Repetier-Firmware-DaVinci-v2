#pragma once
// Due digital pin numbers. 92..99 are private to buildroot/davinci.py.
// Physical PB3..PB9 and PB24 were numbered 118..125 in the 1.0.4 port.
#define ORIG_X_STEP_PIN 15
#define ORIG_X_DIR_PIN 14
#define ORIG_X_ENABLE_PIN 29
#define ORIG_X_MIN_PIN 11
#define ORIG_X_MAX_PIN -1
#define ORIG_Y_STEP_PIN 30
#define ORIG_Y_DIR_PIN 12
#define ORIG_Y_ENABLE_PIN 69
#define ORIG_Y_MIN_PIN 68
#define ORIG_Y_MAX_PIN -1
#define ORIG_Z_STEP_PIN 93
#define ORIG_Z_DIR_PIN 92
#define ORIG_Z_ENABLE_PIN 94
#define ORIG_Z_MIN_PIN 98
#define ORIG_Z_MAX_PIN -1
#define ORIG_E0_STEP_PIN 96
#define ORIG_E0_DIR_PIN 95
#define ORIG_E0_ENABLE_PIN 97
#define HEATER_0_PIN 16
#define HEATER_1_PIN 17
#define TEMP_0_PIN 13 // SAM ADC channels, not digital pin numbers
#define TEMP_1_PIN 14
#define ORIG_FAN_PIN 25
#define ORIG_PS_ON_PIN -1
#define LED_PIN -1
#define KILL_PIN -1
#define SUICIDE_PIN -1
#define SDPOWER -1
#define SDSS 55
#define ORIG_SDCARDDETECT 74
#define SD_SOFT_MISO_PIN 73
#define SD_SOFT_MOSI_PIN 43
#define SD_SOFT_SCK_PIN 42
#define MOSI_PIN SD_SOFT_MOSI_PIN
#define MISO_PIN SD_SOFT_MISO_PIN
#define SCK_PIN SD_SOFT_SCK_PIN
#define ENABLE_SOFTWARE_SPI_CLASS 1
#define EEPROM_AVAILABLE EEPROM_SDCARD
#define UI_DISPLAY_RS_PIN 8
#define UI_DISPLAY_RW_PIN -1
#define UI_DISPLAY_ENABLE_PIN 99
#define UI_DISPLAY_D0_PIN 34
#define UI_DISPLAY_D1_PIN 35
#define UI_DISPLAY_D2_PIN 36
#define UI_DISPLAY_D3_PIN 37
#define UI_DISPLAY_D4_PIN 38
#define UI_DISPLAY_D5_PIN 39
#define UI_DISPLAY_D6_PIN 40
#define UI_DISPLAY_D7_PIN 41
#define UI_DELAYPERCHAR 320
#define BEEPER_PIN 66
#define UI_ENCODER_CLICK 76
#define UI_BACK_PIN 75
#define UI_HAS_BACK_KEY 1
#define E0_PINS ORIG_E0_STEP_PIN, ORIG_E0_DIR_PIN, ORIG_E0_ENABLE_PIN,
#define E1_PINS
#define E2_PINS
