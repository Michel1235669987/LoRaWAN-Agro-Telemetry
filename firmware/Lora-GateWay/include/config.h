#pragma once
#include <stddef.h>
#include <stdint.h>

namespace Config {
constexpr char RECEIVER_ID[] = "FIELD-RX-01";
constexpr char FIRMWARE_VERSION[] = "1.0.0";
constexpr uint32_t SERIAL_BAUD = 115200;
constexpr uint32_t HEARTBEAT_INTERVAL_MS = 5000;
// Frecuencia acordada para la primera prueba, en el plan de referencia AU915.
// LoRa punto a punto: un SX1262 escucha un canal fijo, sin hopping.
constexpr uint32_t RF_FREQUENCY = 917400000;
constexpr uint8_t LORA_BANDWIDTH = 0; // Heltec: 0=125, 1=250, 2=500 kHz.
constexpr uint16_t BANDWIDTH_KHZ[] = {125, 250, 500};
constexpr uint8_t LORA_SPREADING_FACTOR = 7;
constexpr uint8_t LORA_CODINGRATE = 1; // Heltec: 1 equivale a 4/5.
constexpr uint16_t LORA_PREAMBLE_LENGTH = 8;
constexpr uint16_t LORA_SYMBOL_TIMEOUT = 0;
constexpr bool LORA_CRC_ON = true;
constexpr bool LORA_FIX_LENGTH_PAYLOAD_ON = false; // Cabecera explicita.
constexpr bool LORA_IQ_INVERSION_ON = false;
constexpr bool LORA_RX_CONTINUOUS = true;
constexpr bool LORA_PUBLIC_NETWORK = false; // Sync word SX1262 privado: 0x1424.
constexpr uint16_t EXPECTED_PAYLOAD_SIZE = 8;
constexpr size_t MAX_RADIO_PAYLOAD_SIZE = 255; // Limite del driver instalado.
constexpr size_t JSON_BUFFER_SIZE = 1400; // Incluye hasta 510 caracteres hex.
constexpr uint8_t OLED_ADDRESS = 0x3C;
constexpr uint32_t OLED_I2C_FREQUENCY = 500000;

static_assert(LORA_BANDWIDTH < 3, "BW no soportado por esta configuracion");
static_assert(LORA_CODINGRATE >= 1 && LORA_CODINGRATE <= 4, "CR invalido");
static_assert(EXPECTED_PAYLOAD_SIZE == 8, "El protocolo tiene 8 bytes");
} // namespace Config
