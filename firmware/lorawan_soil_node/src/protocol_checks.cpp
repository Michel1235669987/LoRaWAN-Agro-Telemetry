#include "protocol.h"
// Pruebas ejecutadas por el compilador en cada `platformio run`, sin placa.
namespace {
using namespace Protocol;
constexpr Payload example = encode(1, 125, moistureRaw(32.5), temperatureRaw(14.27), 0);
static_assert(example.bytes[0] == 0x01 && example.bytes[1] == 0x00
    && example.bytes[2] == 0x7D && example.bytes[3] == 0x01
    && example.bytes[4] == 0x45 && example.bytes[5] == 0x05
    && example.bytes[6] == 0x93 && example.bytes[7] == 0x00,
    "Vector esperado: 01 00 7D 01 45 05 93 00");
static_assert(decodeU16(example.bytes[1], example.bytes[2]) == 125, "Sequence BE");
static_assert(decodeU16(example.bytes[3], example.bytes[4]) == 325, "Humedad x10 BE");
static_assert(decodeTemperature(example) == 1427, "Temperatura x100 BE");
constexpr Payload negative = encode(6, 65535, moistureRaw(100), temperatureRaw(-10.25), 0);
static_assert(negative.bytes[5] == 0xFB && negative.bytes[6] == 0xFF,
    "-10.25 C debe codificarse FB FF");
static_assert(decodeTemperature(negative) == -1025, "Signed BE roundtrip");
static_assert(temperatureRaw(-0.125) == -13 && temperatureRaw(0.125) == 13, "Redondeo");
static_assert(temperatureRaw(-55) == -5500 && temperatureRaw(125) == 12500, "Limites DS18B20");
static_assert(moistureRaw(0) == 0 && moistureRaw(100) == 1000, "Limites humedad");
static_assert(nextSequence(0) == 1 && nextSequence(65535) == 0, "Wrap uint16");
constexpr Payload invalid = encode(1, 0, INVALID_MOISTURE, INVALID_TEMPERATURE,
    DS18B20_ERROR | MOISTURE_INVALID | SEQUENCE_RESTART);
static_assert(invalid.bytes[3] == 0xFF && invalid.bytes[4] == 0xFF
    && invalid.bytes[5] == 0x80 && invalid.bytes[6] == 0 && invalid.bytes[7] == 7,
    "Sentinelas y bits status");
static_assert(decodeTemperature(invalid) == -32768, "Sentinela signed");
} // namespace
