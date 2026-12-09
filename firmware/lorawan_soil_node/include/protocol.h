#pragma once
#include <stdint.h>
#include <stddef.h>

namespace Protocol {
constexpr size_t PAYLOAD_SIZE = 8;
constexpr uint8_t DS18B20_ERROR = 1u << 0;
constexpr uint8_t MOISTURE_INVALID = 1u << 1;
constexpr uint8_t SEQUENCE_RESTART = 1u << 2;
constexpr uint16_t INVALID_MOISTURE = UINT16_MAX;
constexpr int16_t INVALID_TEMPERATURE = INT16_MIN;
struct Payload { uint8_t bytes[PAYLOAD_SIZE]; };
static_assert(sizeof(Payload) == 8, "El payload debe tener exactamente 8 bytes");

// Solo llamar con mediciones finitas y validadas dentro de su rango.
// Redondeo al mas cercano, mitades alejadas de cero, igual que round().
constexpr int16_t temperatureRaw(double c) {
    return static_cast<int16_t>(c * 100.0 + (c >= 0.0 ? 0.5 : -0.5));
}
constexpr uint16_t moistureRaw(double percent) {
    return static_cast<uint16_t>(percent * 10.0 + 0.5);
}
constexpr Payload encode(uint8_t node, uint16_t sequence, uint16_t moisture,
                         int16_t temperature, uint8_t status) {
    return {{node,
        static_cast<uint8_t>(sequence >> 8), static_cast<uint8_t>(sequence),
        static_cast<uint8_t>(moisture >> 8), static_cast<uint8_t>(moisture),
        static_cast<uint8_t>(static_cast<uint16_t>(temperature) >> 8),
        static_cast<uint8_t>(static_cast<uint16_t>(temperature)), status}};
}
constexpr uint16_t decodeU16(uint8_t hi, uint8_t lo) {
    return static_cast<uint16_t>((static_cast<uint16_t>(hi) << 8) | lo);
}
constexpr int32_t decodeTemperature(const Payload &p) {
    return (p.bytes[5] & 0x80u)
        ? static_cast<int32_t>(decodeU16(p.bytes[5], p.bytes[6])) - 65536
        : decodeU16(p.bytes[5], p.bytes[6]);
}
constexpr uint16_t nextSequence(uint16_t sequence) {
    return static_cast<uint16_t>(sequence + 1u);
}
inline void toHex(const Payload &payload, char (&hex)[17]) {
    constexpr char digits[] = "0123456789ABCDEF";
    for (size_t i = 0; i < PAYLOAD_SIZE; ++i) {
        hex[2 * i] = digits[payload.bytes[i] >> 4];
        hex[2 * i + 1] = digits[payload.bytes[i] & 0x0f];
    }
    hex[16] = '\0';
}
} // namespace Protocol
