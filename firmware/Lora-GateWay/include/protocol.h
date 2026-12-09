#pragma once
#include <stdint.h>

struct SensorPacket {
    uint8_t nodeId = 0;
    uint16_t sequence = 0;
    uint16_t moistureX10 = 0;
    int16_t temperatureX100 = 0;
    uint8_t status = 0;
    bool decoded = false;
    bool valid = false;
    bool moistureValid = false;
    bool temperatureValid = false;
    bool sequenceRestart = false;
};
SensorPacket decodePacket(const uint8_t* data, uint16_t size);
