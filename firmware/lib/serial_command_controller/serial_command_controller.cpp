#include "serial_command_controller.h"

#include "config.h"

#include <stdlib.h>
#include <string.h>

#include "calibration.h"
#include "dipole_model.h"
#include "runtime_settings.h"
#include "state_machine.h"

#if DEBUG_SERIAL_COMMAND_CONTROLLER_SERIAL
#define SERIAL_COMMAND_LOG_PRINT(...) Serial.print(__VA_ARGS__)
#define SERIAL_COMMAND_LOG_PRINTLN(...) Serial.println(__VA_ARGS__)
#else
#define SERIAL_COMMAND_LOG_PRINT(...)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  \
    do {                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               \
    } while (0)
#define SERIAL_COMMAND_LOG_PRINTLN(...)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                \
    do {                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               \
    } while (0)
#endif

namespace {
    uint8_t encode_state(StateMachine::State state)
    {
        switch (state) {
            case StateMachine::State::BOOT:
                return 0;
            case StateMachine::State::CHECK_SENSORS:
                return 1;
            case StateMachine::State::SENSOR_ERROR:
                return 2;
            case StateMachine::State::SENSOR_RECONNECT:
                return 3;
            case StateMachine::State::CALIBRATION_FROM_FILE:
                return 4;
            case StateMachine::State::CALIBRATE_COLLECT:
                return 5;
            case StateMachine::State::CALIBRATE_COMPUTE:
                return 6;
            case StateMachine::State::RUNNING:
                return 7;
            case StateMachine::State::RUNNING_WITHOUT_CALIBRATION:
                return 8;
            case StateMachine::State::SLEEP:
                return 9;
        }
        return 0xFF;
    }

    uint8_t encode_load_state(Calibration::LoadState state)
    {
        switch (state) {
            case Calibration::LoadState::NO_FILE_USING_DEFAULTS:
                return 0;
            case Calibration::LoadState::FROM_FILE:
                return 1;
            case Calibration::LoadState::CALIBRATION_FAILED:
                return 2;
            case Calibration::LoadState::CALIBRATION_SUCCESSFUL_SAVED:
                return 3;
            case Calibration::LoadState::CALIBRATION_SUCCESSFUL_SAVED_FAILED:
                return 4;
        }
        return 0xFF;
    }
}

SerialCommandController::SerialCommandController(StateMachine& state_machine, DipoleModel& dipole_model)
: m_state_machine(state_machine)
, m_dipole_model(dipole_model)
{
}

void SerialCommandController::begin()
{
    const bool usb_was_mounted = TinyUSBDevice.mounted();
    if (usb_was_mounted) {
        TinyUSBDevice.detach();
    }

    m_serial.begin(115200);
    m_serial.setStringDescriptor("Settings CLI");

    if (usb_was_mounted) {
        delay(10);
        TinyUSBDevice.attach();
    }

    SERIAL_COMMAND_LOG_PRINTLN("SerialCommandController: CDC interface initialized");
}

void SerialCommandController::task()
{
    while (m_serial.available() > 0) {
        const int incoming = m_serial.read();
        if (incoming == '\r') {
            continue;
        }

        if (incoming == '\n') {
            if (m_command_overflow) {
                sendStatus(UNKNOWN_COMMAND_ID, StatusCode::MALFORMED_FRAME);
            }
            else {
                m_command_buffer[m_command_length] = '\0';
                processCommand(m_command_buffer);
            }
            m_command_length = 0;
            m_command_overflow = false;
            continue;
        }

        if (m_command_overflow) {
            continue;
        }
        if (m_command_length < COMMAND_BUFFER_SIZE - 1) {
            m_command_buffer[m_command_length++] = static_cast<char>(incoming);
        }
        else {
            m_command_overflow = true;
        }
    }
}

void SerialCommandController::processCommand(char* command)
{
    SERIAL_COMMAND_LOG_PRINT("SerialCommandController: request ");
    SERIAL_COMMAND_LOG_PRINTLN(command);

    if (command[0] != '@') {
        sendStatus(UNKNOWN_COMMAND_ID, StatusCode::MALFORMED_FRAME);
        return;
    }

    char* context = nullptr;
    char* command_text = strtok_r(command + 1, " \t", &context);
    uint32_t command_value;
    if (!parseUnsigned(command_text, command_value) || command_value > UINT8_MAX) {
        sendStatus(UNKNOWN_COMMAND_ID, StatusCode::MALFORMED_FRAME);
        return;
    }

    const uint8_t command_id = static_cast<uint8_t>(command_value);
    switch (static_cast<CommandId>(command_id)) {
        case CommandId::HELLO:
            if (strtok_r(nullptr, " \t", &context) != nullptr) {
                sendStatus(command_id, StatusCode::INVALID_ARGUMENT);
                return;
            }
            m_serial.print('!');
            m_serial.print(command_id);
            m_serial.print(' ');
            m_serial.print(static_cast<uint8_t>(StatusCode::OK));
            m_serial.print(' ');
            m_serial.println(PROTOCOL_VERSION);
            return;

        case CommandId::GET_SETTINGS:
            if (strtok_r(nullptr, " \t", &context) != nullptr) {
                sendStatus(command_id, StatusCode::INVALID_ARGUMENT);
                return;
            }
            sendSettings(command_id);
            return;

        case CommandId::GET_CALIBRATION_STATUS:
            if (strtok_r(nullptr, " \t", &context) != nullptr) {
                sendStatus(command_id, StatusCode::INVALID_ARGUMENT);
                return;
            }
            sendCalibrationStatus(command_id);
            return;

        case CommandId::START_CALIBRATION:
            if (strtok_r(nullptr, " \t", &context) != nullptr) {
                sendStatus(command_id, StatusCode::INVALID_ARGUMENT);
                return;
            }
            startCalibration(command_id);
            return;

        case CommandId::GET_CALIBRATION_DATA:
            if (strtok_r(nullptr, " \t", &context) != nullptr) {
                sendStatus(command_id, StatusCode::INVALID_ARGUMENT);
                return;
            }
            sendCalibrationData(command_id);
            return;

        case CommandId::SET_PARAMETER: {
            char* parameter_text = strtok_r(nullptr, " \t", &context);
            char* value_text = strtok_r(nullptr, " \t", &context);
            uint32_t parameter_value;
            uint32_t value;
            if (parameter_text == nullptr || value_text == nullptr || strtok_r(nullptr, " \t", &context) != nullptr || !parseUnsigned(parameter_text, parameter_value) || !parseUnsigned(value_text, value) || parameter_value > UINT8_MAX || value > UINT8_MAX) {
                sendStatus(command_id, StatusCode::INVALID_ARGUMENT);
                return;
            }

            const RuntimeSettings::SetResult result = RuntimeSettings::instance().setParameter(static_cast<uint8_t>(parameter_value), static_cast<uint8_t>(value));
            if (result == RuntimeSettings::SetResult::UNKNOWN_PARAMETER) {
                sendStatus(command_id, StatusCode::UNKNOWN_PARAMETER);
                return;
            }
            if (result == RuntimeSettings::SetResult::INVALID_VALUE) {
                sendStatus(command_id, StatusCode::INVALID_ARGUMENT);
                return;
            }

            sendSettings(command_id);
            return;
        }

        default:
            sendStatus(command_id, StatusCode::UNKNOWN_COMMAND);
            return;
    }
}

void SerialCommandController::sendStatus(uint8_t command_id, StatusCode status)
{
    SERIAL_COMMAND_LOG_PRINT("SerialCommandController: response command=");
    SERIAL_COMMAND_LOG_PRINT(command_id);
    SERIAL_COMMAND_LOG_PRINT(" status=");
    SERIAL_COMMAND_LOG_PRINTLN(static_cast<uint8_t>(status));

    m_serial.print('!');
    m_serial.print(command_id);
    m_serial.print(' ');
    m_serial.println(static_cast<uint8_t>(status));
}

void SerialCommandController::sendSettings(uint8_t command_id)
{
    const RuntimeSettings& settings = RuntimeSettings::instance();
    m_serial.print('!');
    m_serial.print(command_id);
    m_serial.print(' ');
    m_serial.print(static_cast<uint8_t>(StatusCode::OK));
    m_serial.print(' ');
    m_serial.print(settings.ledBrightness());
    m_serial.print(' ');
    m_serial.println(settings.inputGlowEnabled() ? 1 : 0);
}

void SerialCommandController::sendCalibrationStatus(uint8_t command_id)
{
    m_serial.print('!');
    m_serial.print(command_id);
    m_serial.print(' ');
    m_serial.print(static_cast<uint8_t>(StatusCode::OK));
    m_serial.print(' ');
    m_serial.print(encode_state(m_state_machine.get_state()));
    m_serial.print(' ');
    m_serial.print(encode_load_state(m_state_machine.get_calibration_load_state()));
    m_serial.print(' ');
    m_serial.print(Calibration::get_sample_count());
    m_serial.print(' ');
    m_serial.println(CALIBRATION_SAMPLE_COUNT);
}

void SerialCommandController::startCalibration(uint8_t command_id)
{
    const StateMachine::State state = m_state_machine.get_state();
    if (state != StateMachine::State::RUNNING && state != StateMachine::State::RUNNING_WITHOUT_CALIBRATION) {
        sendStatus(command_id, StatusCode::REJECTED);
        return;
    }

    m_state_machine.enter_CALIBRATE_COLLECT();
    m_serial.print('!');
    m_serial.print(command_id);
    m_serial.print(' ');
    m_serial.print(static_cast<uint8_t>(StatusCode::OK));
    m_serial.print(' ');
    m_serial.println(encode_state(m_state_machine.get_state()));
}

void SerialCommandController::sendCalibrationData(uint8_t command_id)
{
    float magnetic_moments[3];
    float offsets[6];
    m_dipole_model.get_magnetic_moments(magnetic_moments);
    m_dipole_model.get_offsets(offsets);

    m_serial.print('!');
    m_serial.print(command_id);
    m_serial.print(' ');
    m_serial.print(static_cast<uint8_t>(StatusCode::OK));
    for (float magnetic_moment : magnetic_moments) {
        m_serial.print(' ');
        m_serial.print(magnetic_moment, 8);
    }
    for (float offset : offsets) {
        m_serial.print(' ');
        m_serial.print(offset, 8);
    }
    m_serial.println();
}

bool SerialCommandController::parseUnsigned(const char* text, uint32_t& value)
{
    if (text == nullptr || *text == '\0' || *text == '-') {
        return false;
    }

    char* end = nullptr;
    const unsigned long parsed_value = strtoul(text, &end, 10);
    if (*end != '\0') {
        return false;
    }

    value = static_cast<uint32_t>(parsed_value);
    return true;
}