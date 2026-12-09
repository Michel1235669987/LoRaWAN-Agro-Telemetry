#include <Arduino.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <LoRaWan_APP.h>
#include <HT_SSD1306Wire.h>
#include <driver/rtc_io.h>
#include <esp_sleep.h>
#include <esp_system.h>
#include <esp_timer.h>
#include <math.h>
#include "config.h"
#include "protocol.h"

namespace {
RTC_DATA_ATTR uint16_t sequence = 0; // Siguiente intento, no siguiente TX exitoso.
RTC_DATA_ATTR uint32_t sequenceMagic = 0;
constexpr uint32_t SEQUENCE_MAGIC = 0x534F494C;
bool sequenceRestart = false;
OneWire oneWire(Config::DS18B20_PIN);
DallasTemperature sensors(&oneWire);
RadioEvents_t radioEvents = {};
enum class TxResult : uint8_t { Idle, Pending, Done, Timeout, GuardTimeout };
volatile TxResult txResult = TxResult::Idle;

struct Reading {
    float temperature = NAN;
    float soil_moisture_percent = NAN;
    uint16_t moisture_adc_raw = 0;
    bool adc_valid = false;
    uint8_t status = 0;
};

// GPIO21 dedicado a RESET OLED. No tocar Vext/GPIO36: cableado externo desconocido.
// RTC hold conserva RESET bajo tambien durante deep sleep y el siguiente arranque.
void holdOledOff() {
    constexpr gpio_num_t pin = static_cast<gpio_num_t>(RST_OLED);
    rtc_gpio_hold_dis(pin);
    rtc_gpio_init(pin);
    rtc_gpio_set_level(pin, 0);
    rtc_gpio_set_direction(pin, RTC_GPIO_MODE_OUTPUT_ONLY);
    rtc_gpio_pullup_dis(pin);
    rtc_gpio_pulldown_en(pin);
    rtc_gpio_hold_en(pin);
}

void optionalOled() {
    if (!Config::ENABLE_OLED) return;
    rtc_gpio_hold_dis(static_cast<gpio_num_t>(RST_OLED));
    rtc_gpio_deinit(static_cast<gpio_num_t>(RST_OLED));
    static SSD1306Wire display(0x3c, 400000, SDA_OLED, SCL_OLED,
                              GEOMETRY_128_64, RST_OLED);
    // Solo opcion de banco. No corta Vext ni depende de la pantalla para transmitir.
    if (display.init()) {
        display.clear();
        display.drawString(0, 0, "LoRa TX - banco");
        display.display();
    }
}

void onTxDone() {
    if (txResult == TxResult::Pending) txResult = TxResult::Done;
}
void onTxTimeout() {
    if (txResult == TxResult::Pending) txResult = TxResult::Timeout;
}

void initRadio() {
    Mcu.begin(HELTEC_BOARD, SLOW_CLK_TPYE);
    radioEvents.TxDone = onTxDone;
    radioEvents.TxTimeout = onTxTimeout;
    Radio.Init(&radioEvents);
    // Heltec 2.1.7 conserva ImageCalibrated en RTC pero Radio.Init resetea SX1262.
    // Recalibrar explicitamente despues de cada arranque, incluido deep sleep.
    SX126xCalibrateImage(Config::RF_FREQUENCY);
    Radio.SetChannel(Config::RF_FREQUENCY);
    Radio.SetTxConfig(MODEM_LORA, Config::TX_POWER_DBM, 0, Config::LORA_BW,
        Config::LORA_SF, Config::LORA_CR, Config::LORA_PREAMBLE,
        Config::LORA_FIXED_LENGTH, Config::LORA_CRC, false, 0,
        Config::LORA_IQ_INVERTED, Config::TX_TIMEOUT_MS);
    Radio.SetPublicNetwork(Config::LORA_PUBLIC_NETWORK);
    Radio.Sleep();
}

Reading readSensors() {
    Reading r;
    delay(Config::SENSOR_SETTLE_MS);
    // Redescubrir permite reconectar el sensor tambien en modo banco sin reinicio.
    sensors.begin();
    sensors.setAutoSaveScratchPad(false); // Evitar escrituras EEPROM del sensor.
    sensors.setWaitForConversion(false);
    DeviceAddress address;
    bool conversionRequested = false;
    uint32_t conversionStart = 0;
    if (sensors.getAddress(address, 0) && address[0] == DS18B20MODEL
        && !sensors.isParasitePowerMode()
        && sensors.setResolution(address, Config::DS18B20_RESOLUTION)) {
        const auto request = sensors.requestTemperaturesByAddress(address);
        conversionRequested = request.result;
        conversionStart = request.timestamp;
    }

    // ADC1_CH1, 12 bits; ADC_11db es el nombre de la API Arduino instalada.
    analogReadResolution(Config::ADC_BITS);
    analogSetPinAttenuation(Config::MOISTURE_PIN, ADC_11db);
    analogRead(Config::MOISTURE_PIN); // Desechar primera muestra.
    uint32_t sum = 0;
    r.adc_valid = true;
    for (uint8_t i = 0; i < Config::MOISTURE_SAMPLES; ++i) {
        const uint16_t sample = analogRead(Config::MOISTURE_PIN);
        sum += sample;
        if (sample == 0 || sample >= Config::ADC_MAX) r.adc_valid = false;
        delay(Config::MOISTURE_SAMPLE_GAP_MS);
    }
    r.moisture_adc_raw = static_cast<uint16_t>(
        (sum + Config::MOISTURE_SAMPLES / 2) / Config::MOISTURE_SAMPLES);
    if (Config::CALIBRATION_USABLE && r.adc_valid) {
        const double span = Config::CALIBRATION_USABLE
            ? Config::MOISTURE_ADC_WET - Config::MOISTURE_ADC_DRY : 1.0f;
        const double percent = 100.0 * (r.moisture_adc_raw
            - Config::MOISTURE_ADC_DRY) / span;
        r.soil_moisture_percent = static_cast<float>(fmin(100.0, fmax(0.0, percent)));
    } else {
        r.status |= Protocol::MOISTURE_INVALID;
    }

    if (conversionRequested) {
        // Solapar el ADC con la conversion, pero esperar los 750 ms completos.
        while (static_cast<uint32_t>(millis() - conversionStart)
               < Config::DS18B20_CONVERSION_MS) delay(1);
        if (sensors.isConversionComplete()) {
            const float c = sensors.getTempC(address); // Incluye validacion CRC.
            if (isfinite(c) && c != DEVICE_DISCONNECTED_C && c >= -55.0f && c <= 125.0f)
                r.temperature = c;
        }
    }
    if (!isfinite(r.temperature)) r.status |= Protocol::DS18B20_ERROR;
    if (sequenceRestart) r.status |= Protocol::SEQUENCE_RESTART;
    return r;
}

void printNumberOrNull(float value, uint8_t decimals) {
    if (isfinite(value)) Serial.print(value, decimals);
    else Serial.print("null");
}

void printRadioFields() {
    Serial.printf(",\"frequency_mhz\":%.1f,\"sf\":%u,\"bw_khz\":%u,\"coding_rate\":\"4/%u\",\"tx_power_dbm\":%d",
        Config::RF_FREQUENCY / 1000000.0, Config::LORA_SF,
        125u << Config::LORA_BW, 4u + Config::LORA_CR, Config::TX_POWER_DBM);
}

void printTxEvent(const Reading &r, const Protocol::Payload &p, uint16_t sentSequence) {
    char hex[17];
    Protocol::toHex(p, hex);
    Serial.printf("{\"type\":\"tx_event\",\"phase\":\"attempt\",\"node_id\":%u,\"sequence\":%u,\"soil_temperature_c\":",
                  Config::NODE_ID, sentSequence);
    printNumberOrNull(r.temperature, 2);
    Serial.print(",\"soil_moisture_percent\":");
    printNumberOrNull(r.soil_moisture_percent, 1);
    Serial.printf(",\"moisture_adc_raw\":%u,\"adc_valid\":%s,\"moisture_calibration_valid\":%s,\"status\":%u,\"payload_hex\":\"%s\"",
        r.moisture_adc_raw, r.adc_valid ? "true" : "false",
        Config::CALIBRATION_USABLE ? "true" : "false", r.status, hex);
    printRadioFields();
    Serial.println("}");
}

void transmitOnce() {
    const Reading r = readSensors();
    const uint16_t sentSequence = sequence;
    const uint16_t moisture = isfinite(r.soil_moisture_percent)
        ? Protocol::moistureRaw(r.soil_moisture_percent) : Protocol::INVALID_MOISTURE;
    const int16_t temperature = isfinite(r.temperature)
        ? Protocol::temperatureRaw(r.temperature) : Protocol::INVALID_TEMPERATURE;
    auto payload = Protocol::encode(Config::NODE_ID, sentSequence, moisture, temperature, r.status);
    printTxEvent(r, payload, sentSequence);
    Radio.Standby();
    txResult = TxResult::Pending;
    // Consumir UNA secuencia justo al entregar un intento al controlador.
    // Un timeout no reutiliza ese numero; no hay retransmisiones automaticas.
    sequence = Protocol::nextSequence(sequence);
    sequenceRestart = false;
    const uint32_t txStart = millis();
    Radio.Send(payload.bytes, Protocol::PAYLOAD_SIZE);
    while (txResult == TxResult::Pending) {
        Radio.IrqProcess();
        if (txResult == TxResult::Pending
            && static_cast<uint32_t>(millis() - txStart) >= Config::TX_GUARD_MS) {
            txResult = TxResult::GuardTimeout;
        }
        delay(1);
    }
    const TxResult result = txResult;
    // Standby aborta TX si falta la IRQ; Sleep emite el comando real al SX1262.
    Radio.Standby();
    Radio.Sleep();
    txResult = TxResult::Idle;
    const char *name = result == TxResult::Done ? "tx_done"
        : result == TxResult::Timeout ? "tx_timeout" : "tx_guard_timeout";
    Serial.printf("{\"type\":\"%s\",\"node_id\":%u,\"sequence\":%u,\"elapsed_ms\":%lu,\"next_sequence\":%u,\"rx_confirmed\":false}\n",
        name, Config::NODE_ID, sentSequence,
        static_cast<unsigned long>(millis() - txStart), sequence);
}

void waitForNextCycle(int64_t cycleStartUs) {
    holdOledOff();
    const int64_t intervalUs = static_cast<int64_t>(Config::TX_INTERVAL_SECONDS) * 1000000LL;
    if (Config::FIELD_MODE) {
        Serial.printf("{\"type\":\"deep_sleep\",\"interval_seconds\":%lu,\"next_sequence\":%u}\n",
                      static_cast<unsigned long>(Config::TX_INTERVAL_SECONDS), sequence);
        Serial.flush();
        const int64_t remaining = intervalUs - (esp_timer_get_time() - cycleStartUs);
        // Restar el tiempo activo al periodo configurado.
        const uint64_t sleepUs = remaining > 0 ? remaining : 1000;
        const esp_err_t error = esp_sleep_enable_timer_wakeup(sleepUs);
        if (error == ESP_OK) {
            esp_deep_sleep_start();
        }
        Serial.printf("{\"type\":\"sleep_error\",\"code\":%d}\n", static_cast<int>(error));
    }
    // Banco o fallo de configuracion de wakeup: radio dormida, sin bucle ocupado.
    while (esp_timer_get_time() - cycleStartUs < intervalUs) delay(10);
}
} // namespace

void setup() {
    holdOledOff(); // Antes de Serial, radio o sensores. Nunca inicializar OLED por defecto.
    Serial.begin(115200);

    const bool retained = esp_reset_reason() == ESP_RST_DEEPSLEEP
        && esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_TIMER
        && sequenceMagic == SEQUENCE_MAGIC;
    if (!retained) {
        sequence = 0;
        sequenceMagic = SEQUENCE_MAGIC;
        sequenceRestart = true;
    }
    Serial.printf("{\"type\":\"boot\",\"sequence_retained\":%s,\"next_sequence\":%u,\"reset_reason\":%d}\n",
        retained ? "true" : "false", sequence, static_cast<int>(esp_reset_reason()));
    initRadio();
    holdOledOff();
    Serial.printf("{\"type\":\"tx_ready\",\"node_id\":%u", Config::NODE_ID);
    printRadioFields();
    Serial.printf(",\"preamble\":%u,\"crc\":%s,\"iq_inverted\":%s,\"oled_enabled\":%s,\"field_mode\":%s,\"quick_test_mode\":%s,\"interval_seconds\":%lu,\"moisture_calibration_valid\":%s}\n",
        Config::LORA_PREAMBLE, Config::LORA_CRC ? "true" : "false",
        Config::LORA_IQ_INVERTED ? "true" : "false", Config::ENABLE_OLED ? "true" : "false",
        Config::FIELD_MODE ? "true" : "false", Config::TX_INTERVAL_SECONDS == 10 ? "true" : "false",
        static_cast<unsigned long>(Config::TX_INTERVAL_SECONDS),
        Config::CALIBRATION_USABLE ? "true" : "false");
}

void loop() {
    // Primer ciclo: incluir tiempo de inicializacion medido por esp_timer.
    static bool firstCycle = true;
    const int64_t cycleStartUs = firstCycle ? 0 : esp_timer_get_time();
    firstCycle = false;
    optionalOled();
    transmitOnce();
    waitForNextCycle(cycleStartUs);
}
