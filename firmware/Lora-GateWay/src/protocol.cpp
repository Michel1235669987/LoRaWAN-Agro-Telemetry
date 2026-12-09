#include "protocol.h"
#include "config.h"

namespace {
constexpr uint16_t readBigEndian(uint8_t hi, uint8_t lo) {
    return (static_cast<uint16_t>(hi) << 8) | lo;
}
// Complemento a dos explicito: sin casts fuera de rango ni padding/alineacion.
constexpr int16_t readSignedBigEndian(uint8_t hi, uint8_t lo) {
    return static_cast<int16_t>(readBigEndian(hi, lo) >= 0x8000
        ? static_cast<int32_t>(readBigEndian(hi, lo)) - 65536
        : readBigEndian(hi, lo));
}
constexpr bool validMoisture(uint16_t raw, uint8_t status) {
    return !(status & 0x02) && raw <= 1000; // Excluye 0xFFFF.
}
constexpr bool validTemperature(int16_t raw, uint8_t status) {
    return !(status & 0x01) && raw >= -5500 && raw <= 12500; // Excluye 0x8000.
}
// Comprobaciones durante la compilacion, sin ejecutarlas en placa.
static_assert(readBigEndian(0x00, 0x7D) == 125, "Sequence big endian");
static_assert(readBigEndian(0x01, 0x45) == 325, "Humedad x10");
static_assert(readSignedBigEndian(0x05, 0x93) == 1427, "Temperatura positiva");
static_assert(readSignedBigEndian(0xEA, 0x84) == -5500, "Temperatura negativa");
static_assert(readSignedBigEndian(0xFF, 0xFF) == -1, "Temperatura -0.01 C");
static_assert(readSignedBigEndian(0x80, 0x00) == -32768, "Minimo int16");
static_assert(validMoisture(0, 0) && validMoisture(1000, 0) && !validMoisture(1001, 0));
static_assert(validTemperature(-5500, 0) && validTemperature(12500, 0));
static_assert(!validTemperature(-5501, 0) && !validTemperature(12501, 0));
static_assert(!validMoisture(UINT16_MAX, 0) && !validTemperature(INT16_MIN, 0));
static_assert(!validMoisture(500, 0x02) && !validTemperature(2000, 0x01));
}
SensorPacket decodePacket(const uint8_t* data, uint16_t size) {
    SensorPacket packet;
    if (data == nullptr || size != Config::EXPECTED_PAYLOAD_SIZE) return packet;
    // Binario en LoRa reduce airtime; JSON se usa solo entre RX y PC.
    packet.nodeId = data[0];
    // Sequence identifica la muestra. El servidor calculara perdidas/PDR.
    packet.sequence = readBigEndian(data[1], data[2]);
    packet.moistureX10 = readBigEndian(data[3], data[4]);
    packet.temperatureX100 = readSignedBigEndian(data[5], data[6]);
    packet.status = data[7];
    packet.decoded = true;
    packet.valid = true; // RxDone entrego una trama completa de ocho bytes.
    packet.moistureValid = validMoisture(packet.moistureX10, packet.status);
    packet.temperatureValid = validTemperature(packet.temperatureX100, packet.status);
    packet.sequenceRestart = (packet.status & 0x04) != 0;
    return packet;
}
