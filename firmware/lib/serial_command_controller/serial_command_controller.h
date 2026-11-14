#pragma once

#include <Adafruit_TinyUSB.h>
#include <Arduino.h>

class DipoleModel;
class StateMachine;

class SerialCommandController {
public:
    enum class CommandId : uint8_t {
        HELLO = 0x00,
        GET_SETTINGS = 0x01,
        SET_PARAMETER = 0x02,
        START_CALIBRATION = 0x10,
        GET_CALIBRATION_STATUS = 0x11,
        GET_CALIBRATION_DATA = 0x12,
        GET_RUNTIME_CONFIG = 0x20,
        SET_RUNTIME_CONFIG = 0x21,
    };

    enum class StatusCode : uint8_t {
        OK = 0,
        MALFORMED_FRAME = 1,
        UNKNOWN_COMMAND = 2,
        INVALID_ARGUMENT = 3,
        REJECTED = 4,
        UNKNOWN_PARAMETER = 5,
    };

    static constexpr uint8_t PROTOCOL_VERSION = 1;

    SerialCommandController(StateMachine& state_machine, DipoleModel& dipole_model);
    void begin();
    void task();

private:
    static constexpr size_t COMMAND_BUFFER_SIZE = 64;
    static constexpr uint8_t UNKNOWN_COMMAND_ID = 0xFF;

    Adafruit_USBD_CDC m_serial;
    StateMachine& m_state_machine;
    DipoleModel& m_dipole_model;
    char m_command_buffer[COMMAND_BUFFER_SIZE]{};
    size_t m_command_length{0};
    bool m_command_overflow{false};

    void processCommand(char* command);
    void sendStatus(uint8_t command_id, StatusCode status);
    void sendSettings(uint8_t command_id);
    void startCalibration(uint8_t command_id);
    void sendCalibrationStatus(uint8_t command_id);
    void sendCalibrationData(uint8_t command_id);

    static bool parseUnsigned(const char* text, uint32_t& value);
};