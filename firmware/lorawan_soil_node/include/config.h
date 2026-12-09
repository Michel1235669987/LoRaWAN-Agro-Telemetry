#pragma once
#include <stdint.h>

namespace Config {
constexpr uint8_t NODE_ID = 1; // Un firmware: cambiar a 2..6 para otros nodos.
constexpr bool ENABLE_OLED = false;
constexpr bool FIELD_MODE = true;       // Deep sleep entre intentos.
constexpr uint32_t TX_INTERVAL_SECONDS = 900; // Periodo entre intentos de campo, en segundos.

constexpr uint32_t RF_FREQUENCY = 917400000;
constexpr uint8_t LORA_SF = 7;
constexpr uint8_t LORA_BW = 0; // API Heltec: 0 = 125 kHz.
constexpr uint8_t LORA_CR = 1; // API Heltec: 1 = 4/5.
constexpr uint16_t LORA_PREAMBLE = 8;
constexpr bool LORA_CRC = true;
constexpr bool LORA_IQ_INVERTED = false;
constexpr bool LORA_FIXED_LENGTH = false; // Cabecera explicita; datos siempre 8 B.
constexpr bool LORA_PUBLIC_NETWORK = false; // Sync word privado 0x1424.
constexpr int8_t TX_POWER_DBM = 14;
constexpr uint32_t TX_TIMEOUT_MS = 3000;
constexpr uint32_t TX_GUARD_MS = 5000;

constexpr uint8_t DS18B20_PIN = 4;
constexpr uint8_t MOISTURE_PIN = 2;
constexpr uint8_t DS18B20_RESOLUTION = 12;
constexpr uint32_t DS18B20_CONVERSION_MS = 750;
constexpr uint32_t SENSOR_SETTLE_MS = 100;
constexpr uint8_t ADC_BITS = 12; // Atenuacion ADC_11db en main.cpp.
constexpr uint16_t ADC_MAX = (1u << ADC_BITS) - 1u;
constexpr uint8_t MOISTURE_SAMPLES = 16;
constexpr uint32_t MOISTURE_SAMPLE_GAP_MS = 5;

// Medias ADC de las 30 lecturas aceptadas por condicion el 2026-11-24.
constexpr bool MOISTURE_CALIBRATION_VALID = true;
constexpr double MOISTURE_ADC_DRY = 89631.0 / 30.0;
constexpr double MOISTURE_ADC_WET = 39457.0 / 30.0;
constexpr bool CALIBRATION_USABLE = MOISTURE_CALIBRATION_VALID
    && MOISTURE_ADC_DRY > 0 && MOISTURE_ADC_DRY < ADC_MAX
    && MOISTURE_ADC_WET > 0 && MOISTURE_ADC_WET < ADC_MAX
    && MOISTURE_ADC_DRY != MOISTURE_ADC_WET;

static_assert(NODE_ID >= 1 && NODE_ID <= 6, "NODE_ID debe estar entre 1 y 6");
static_assert(TX_INTERVAL_SECONDS > 0 && MOISTURE_SAMPLES > 0, "Configuracion invalida");
static_assert(TX_GUARD_MS > TX_TIMEOUT_MS, "El guard debe superar al timeout");
} // namespace Config
