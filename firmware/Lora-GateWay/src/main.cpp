#include <Arduino.h>
#include "LoRaWan_APP.h"
#include "HT_SSD1306Wire.h"
#include <esp_log.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include "config.h"
#include "protocol.h"

namespace {
// Nunca tratar un payload binario como cadena de texto.
struct Reception {
    uint8_t payload[Config::MAX_RADIO_PAYLOAD_SIZE] = {};
    uint16_t size = 0;
    uint16_t copiedSize = 0;
    uint32_t millisAtRx = 0;
    int16_t rssi = 0;
    int8_t snr = 0; // Heltec 2.1.7 entrega dB enteros, no cuartos de dB.
} reception;

struct Counters {
    uint32_t total = 0, valid = 0, invalid = 0, errors = 0, timeouts = 0;
    uint32_t radioErrors = 0;
} counters;

RadioEvents_t radioEvents = {};
bool packetPending = false, errorPending = false, timeoutPending = false;
bool radioReady = false, oledReady = false;
uint32_t lastHeartbeat = 0;
char jsonBuffer[Config::JSON_BUFFER_SIZE];
char hexBuffer[Config::MAX_RADIO_PAYLOAD_SIZE * 2 + 1];
SSD1306Wire display(Config::OLED_ADDRESS, Config::OLED_I2C_FREQUENCY,
                    SDA_OLED, SCL_OLED, GEOMETRY_128_64, RST_OLED);

// lora_printf tambien se usa en la biblioteca precompilada. Solo registrar
// avisos: sin Serial ni asignaciones de memoria dentro del controlador.
portMUX_TYPE diagnosticMux = portMUX_INITIALIZER_UNLOCKED;
volatile uint32_t pendingDriverMessages = 0;
volatile bool pendingSpiTimeout = false;

void emitJson(const char* format, ...) __attribute__((format(printf, 1, 2)));
void emitJson(const char* format, ...) {
    va_list args;
    va_start(args, format);
    const int length = vsnprintf(jsonBuffer, sizeof(jsonBuffer), format, args);
    va_end(args);
    if (length < 0 || static_cast<size_t>(length) >= sizeof(jsonBuffer) - 1) {
        Serial.printf("{\"type\":\"diagnostic\",\"receiver_id\":\"%s\","
                      "\"reason\":\"json_buffer_overflow\"}\n", Config::RECEIVER_ID);
        return; // Nunca emitir un JSON truncado.
    }
    jsonBuffer[length] = '\n';
    Serial.write(reinterpret_cast<const uint8_t*>(jsonBuffer), length + 1);
}
void emitRadioError(const char* reason) {
    emitJson("{\"type\":\"radio_error\",\"receiver_id\":\"%s\","
             "\"count\":%lu,\"reason\":\"%s\"}", Config::RECEIVER_ID,
             static_cast<unsigned long>(++counters.radioErrors), reason);
}
bool drainDriverDiagnostics() {
    portENTER_CRITICAL(&diagnosticMux);
    const uint32_t messages = pendingDriverMessages;
    const bool spiTimeout = pendingSpiTimeout;
    pendingDriverMessages = 0;
    pendingSpiTimeout = false;
    portEXIT_CRITICAL(&diagnosticMux);
    if (spiTimeout) emitRadioError("spi_busy_timeout");
    if (messages != 0) {
        emitJson("{\"type\":\"diagnostic\",\"receiver_id\":\"%s\","
                 "\"reason\":\"heltec_driver_messages\",\"count\":%lu}",
                 Config::RECEIVER_ID, static_cast<unsigned long>(messages));
    }
    return spiTimeout;
}

// DIO1 solo marca IrqFired; RxDone/RxError se despachan sincronicamente en
// Radio.IrqProcess(), llamado unicamente en loop(). Rx(0) no inicia el timer
// software de timeout. Estos datos no se comparten con otra tarea/ISR.
void onRxDone(uint8_t* payload, uint16_t size, int16_t rssi, int8_t snr) {
    reception.millisAtRx = millis();
    reception.size = size; // Conservar tamano original incluso ante un fallo.
    reception.copiedSize = payload == nullptr ? 0 :
        (size <= sizeof(reception.payload) ? size : sizeof(reception.payload));
    if (reception.copiedSize != 0)
        memcpy(reception.payload, payload, reception.copiedSize);
    // RSSI: potencia recibida del paquete en dBm. SNR: relacion senal/ruido
    // en dB. Ambos son reportados por SX1262, nunca calculados desde distancia.
    reception.rssi = rssi;
    reception.snr = snr;
    packetPending = true;
}
void onRxError() { errorPending = true; }
void onRxTimeout() { timeoutPending = true; }

void showWaiting() {
    if (!oledReady) return;
    char line[40];
    display.clear();
    display.drawString(0, 0, "RX CAMPO - TESIS");
    snprintf(line, sizeof(line), "%.1f MHz", Config::RF_FREQUENCY / 1e6);
    display.drawString(0, 12, line);
    snprintf(line, sizeof(line), "SF%u BW%u", Config::LORA_SPREADING_FACTOR,
             Config::BANDWIDTH_KHZ[Config::LORA_BANDWIDTH]);
    display.drawString(0, 24, line);
    snprintf(line, sizeof(line), "CR 4/%u", Config::LORA_CODINGRATE + 4);
    display.drawString(0, 36, line);
    display.drawString(0, 48, "Esperando TX...");
    display.display();
}
void initDisplay() {
    pinMode(Vext, OUTPUT);
    digitalWrite(Vext, LOW); // Alimentacion OLED activa en LOW en Heltec V3.
    delay(100);
    oledReady = display.init();
    // connect() de Heltec siempre retorna true; comprobar tambien ACK I2C.
    if (oledReady) {
        Wire.beginTransmission(Config::OLED_ADDRESS);
        oledReady = Wire.endTransmission() == 0;
    }
    if (!oledReady) {
        emitJson("{\"type\":\"diagnostic\",\"receiver_id\":\"%s\","
                 "\"reason\":\"oled_init_failed\"}", Config::RECEIVER_ID);
        return; // Radio/Serial pueden funcionar aunque falle la pantalla.
    }
    display.setFont(ArialMT_Plain_10);
    display.setTextAlignment(TEXT_ALIGN_LEFT);
    display.setContrast(255);
    showWaiting();
}
void showPacket(const SensorPacket& packet) {
    if (!oledReady) return;
    char line[48];
    display.clear();
    display.drawString(0, 0, "RX CAMPO - TESIS");
    if (packet.valid) {
        snprintf(line, sizeof(line), "N:%u Seq:%u", packet.nodeId, packet.sequence);
        display.drawString(0, 12, line);
        char humidity[12] = "--", temperature[12] = "--";
        if (packet.moistureValid)
            snprintf(humidity, sizeof(humidity), "%.1f%%", packet.moistureX10 / 10.0);
        if (packet.temperatureValid)
            snprintf(temperature, sizeof(temperature), "%.1fC", packet.temperatureX100 / 100.0);
        snprintf(line, sizeof(line), "H:%s T:%s", humidity, temperature);
        display.drawString(0, 24, line);
    } else {
        display.drawString(0, 12, "Payload invalido");
        snprintf(line, sizeof(line), "Bytes: %u", reception.size);
        display.drawString(0, 24, line);
    }
    // Cinco filas en 128x64. Agrupar RSSI/SNR evita cortar la ultima fila.
    snprintf(line, sizeof(line), "R:%d dBm S:%d dB", reception.rssi, reception.snr);
    display.drawString(0, 36, line);
    snprintf(line, sizeof(line), "RX:%lu", static_cast<unsigned long>(counters.total));
    display.drawString(0, 48, line);
    display.display(); // String temporales solo donde los exige la API OLED.
}
void emitReady() {
    emitJson("{\"type\":\"receiver_ready\",\"receiver_id\":\"%s\",\"firmware\":\"%s\","
             "\"frequency_mhz\":%.1f,\"sf\":%u,\"bw_khz\":%u,"
             "\"coding_rate\":\"4/%u\",\"payload_size\":%u,\"oled_ready\":%s}",
             Config::RECEIVER_ID, Config::FIRMWARE_VERSION, Config::RF_FREQUENCY / 1e6,
             Config::LORA_SPREADING_FACTOR, Config::BANDWIDTH_KHZ[Config::LORA_BANDWIDTH],
             Config::LORA_CODINGRATE + 4, Config::EXPECTED_PAYLOAD_SIZE,
             oledReady ? "true" : "false");
}
void emitHeartbeat() {
    emitJson("{\"type\":\"heartbeat\",\"receiver_id\":\"%s\",\"uptime_ms\":%lu,"
             "\"rx_total\":%lu,\"rx_valid\":%lu,\"rx_invalid\":%lu,"
             "\"rx_errors\":%lu,\"rx_timeouts\":%lu,\"radio_ready\":%s}",
             Config::RECEIVER_ID, static_cast<unsigned long>(millis()),
             static_cast<unsigned long>(counters.total), static_cast<unsigned long>(counters.valid),
             static_cast<unsigned long>(counters.invalid), static_cast<unsigned long>(counters.errors),
             static_cast<unsigned long>(counters.timeouts), radioReady ? "true" : "false");
}
void processPacket() {
    packetPending = false;
    const bool truncated = reception.copiedSize != reception.size;
    SensorPacket packet = truncated ? SensorPacket{} :
        decodePacket(reception.payload, reception.size);
    ++counters.total;
    if (packet.valid) ++counters.valid;
    else ++counters.invalid;
    constexpr char digits[] = "0123456789ABCDEF";
    for (uint16_t i = 0; i < reception.copiedSize; ++i) {
        hexBuffer[i * 2] = digits[reception.payload[i] >> 4];
        hexBuffer[i * 2 + 1] = digits[reception.payload[i] & 0x0F];
    }
    hexBuffer[reception.copiedSize * 2] = '\0';
    char sensorFields[256] = {};
    if (packet.decoded) {
        char humidity[12] = "null", temperature[12] = "null";
        if (packet.moistureValid)
            snprintf(humidity, sizeof(humidity), "%.1f", packet.moistureX10 / 10.0);
        if (packet.temperatureValid)
            snprintf(temperature, sizeof(temperature), "%.2f", packet.temperatureX100 / 100.0);
        snprintf(sensorFields, sizeof(sensorFields),
                 ",\"node_id\":%u,\"sequence\":%u,\"soil_moisture_percent\":%s,"
                 "\"soil_temperature_c\":%s,\"status\":%u,\"moisture_valid\":%s,"
                 "\"temperature_valid\":%s,\"sequence_restart\":%s",
                 packet.nodeId, packet.sequence, humidity, temperature, packet.status,
                 packet.moistureValid ? "true" : "false", packet.temperatureValid ? "true" : "false",
                 packet.sequenceRestart ? "true" : "false");
    }
    emitJson("{\"type\":\"lora_rx\",\"receiver_id\":\"%s\",\"valid\":%s,\"decoded\":%s,"
             "\"rx_millis\":%lu,\"rx_count\":%lu,\"payload_size\":%u,\"payload_hex\":\"%s\","
             "\"frequency_mhz\":%.1f,\"sf\":%u,\"bw_khz\":%u,\"coding_rate\":\"4/%u\","
             "\"rssi_dbm\":%d,\"snr_db\":%d,\"payload_truncated\":%s%s}",
             Config::RECEIVER_ID, packet.valid ? "true" : "false", packet.decoded ? "true" : "false",
             static_cast<unsigned long>(reception.millisAtRx),
             static_cast<unsigned long>(counters.total), reception.size, hexBuffer,
             Config::RF_FREQUENCY / 1e6, Config::LORA_SPREADING_FACTOR,
             Config::BANDWIDTH_KHZ[Config::LORA_BANDWIDTH], Config::LORA_CODINGRATE + 4,
             reception.rssi, reception.snr, truncated ? "true" : "false", sensorFields);
    showPacket(packet);
}
void initRadio() {
    radioEvents.RxDone = onRxDone;
    radioEvents.RxError = onRxError;
    radioEvents.RxTimeout = onRxTimeout;
    if (Radio.Init(&radioEvents) != 0) {
        emitRadioError("radio_init_failed");
        return;
    }
    Radio.SetChannel(Config::RF_FREQUENCY);
    Radio.SetRxConfig(MODEM_LORA, Config::LORA_BANDWIDTH,
        Config::LORA_SPREADING_FACTOR, Config::LORA_CODINGRATE, 0,
        Config::LORA_PREAMBLE_LENGTH, Config::LORA_SYMBOL_TIMEOUT,
        Config::LORA_FIX_LENGTH_PAYLOAD_ON, 0, Config::LORA_CRC_ON,
        false, 0, Config::LORA_IQ_INVERSION_ON, Config::LORA_RX_CONTINUOUS);
    Radio.SetMaxPayloadLength(MODEM_LORA, Config::MAX_RADIO_PAYLOAD_SIZE);
    Radio.SetPublicNetwork(Config::LORA_PUBLIC_NETWORK);
    // Radio.Init() en 2.1.7 siempre retorna 0. Leer el sync word aporta una
    // comprobacion SPI real, aunque no sustituye una prueba de recepcion RF.
    const uint16_t syncWord = (static_cast<uint16_t>(Radio.Read(REG_LR_SYNCWORD)) << 8)
                            | Radio.Read(REG_LR_SYNCWORD + 1);
    const uint16_t expectedSyncWord = Config::LORA_PUBLIC_NETWORK
        ? LORA_MAC_PUBLIC_SYNCWORD : LORA_MAC_PRIVATE_SYNCWORD;
    const bool spiError = drainDriverDiagnostics();
    if (syncWord != expectedSyncWord || spiError) {
        emitRadioError("radio_config_check_failed");
        return;
    }
    Radio.Rx(0); // true en SetRxConfig + Rx(0) => SetRx(0xFFFFFF), sin timer.
    radioReady = !drainDriverDiagnostics();
    if (radioReady) emitReady();
}
} // namespace

extern "C" void __wrap_lora_printf(const char* format, ...) {
    const bool spiTimeout = format != nullptr && strcmp(format, "spi timeout\r\n") == 0;
    portENTER_CRITICAL(&diagnosticMux);
    if (spiTimeout) pendingSpiTimeout = true;
    else pendingDriverMessages = pendingDriverMessages + 1;
    portEXIT_CRITICAL(&diagnosticMux);
}
void setup() {
    Serial.begin(Config::SERIAL_BAUD);
    Serial.setDebugOutput(false);
    esp_log_level_set("*", ESP_LOG_NONE); // Evitar texto del SDK en el canal NDJSON.
    delay(200);
    initDisplay();
    Mcu.begin(HELTEC_BOARD, SLOW_CLK_TPYE);
    initRadio();
    lastHeartbeat = millis();
}
void loop() {
    if (radioReady) {
        Radio.IrqProcess();
        if (packetPending || errorPending || timeoutPending) {
            Radio.Rx(0); // Rearmar antes del trabajo Serial/OLED; nunca Sleep().
        }
        if (packetPending) processPacket();
        if (errorPending) {
            errorPending = false;
            emitJson("{\"type\":\"rx_error\",\"receiver_id\":\"%s\",\"count\":%lu}",
                     Config::RECEIVER_ID, static_cast<unsigned long>(++counters.errors));
        }
        if (timeoutPending) {
            timeoutPending = false;
            emitJson("{\"type\":\"rx_timeout\",\"receiver_id\":\"%s\",\"count\":%lu}",
                     Config::RECEIVER_ID, static_cast<unsigned long>(++counters.timeouts));
        }
    }
    if (drainDriverDiagnostics()) {
        // Fallo SPI: un simple rearme RX no lo corrige. Evitar espera BUSY
        // repetida; heartbeat informa radio_ready=false hasta reiniciar.
        radioReady = false;
    }
    const uint32_t now = millis();
    if (static_cast<uint32_t>(now - lastHeartbeat) >= Config::HEARTBEAT_INTERVAL_MS) {
        lastHeartbeat = now; // Resta unsigned tolera el desbordamiento de millis().
        emitHeartbeat();
    }
    delay(1); // Ceder al planificador sin pausas largas.
}
