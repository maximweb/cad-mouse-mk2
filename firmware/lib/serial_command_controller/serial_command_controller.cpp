#include "serial_command_controller.h"

#include "config.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "calibration.h"
#include "calibration_limits.h"
#include "capture_mode.h"
#include "diagnostic_snapshot.h"
#include "dipole_model.h"
#include "hid_controller.h"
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
    void print_parameter_value(Adafruit_USBD_CDC& serial, RuntimeSettingsParameter::Type type, uint32_t value)
    {
        if (type == RuntimeSettingsParameter::Type::FLOAT32) {
            float parsed_value;
            memcpy(&parsed_value, &value, sizeof(parsed_value));
            serial.print(parsed_value, 6);
            return;
        }
        if (type != RuntimeSettingsParameter::Type::RGB24) {
            serial.print(value);
            return;
        }

        static constexpr char HEX_DIGITS[] = "0123456789ABCDEF";
        for (int8_t shift = 20; shift >= 0; shift -= 4) {
            serial.print(HEX_DIGITS[(value >> shift) & 0x0F]);
        }
    }

    const char* calibration_load_state_name(Calibration::LoadState state)
    {
        switch (state) {
            case Calibration::LoadState::NO_FILE_USING_DEFAULTS:
                return "NO_FILE_USING_DEFAULTS";
            case Calibration::LoadState::FROM_FILE:
                return "FROM_FILE";
            case Calibration::LoadState::CALIBRATION_FAILED:
                return "CALIBRATION_FAILED";
            case Calibration::LoadState::CALIBRATION_SUCCESSFUL_SAVED:
                return "CALIBRATION_SUCCESSFUL_SAVED";
            case Calibration::LoadState::CALIBRATION_SUCCESSFUL_SAVED_FAILED:
                return "CALIBRATION_SUCCESSFUL_SAVED_FAILED";
        }
        return "UNKNOWN_LOAD_STATE";
    }

    const char* calibration_result_name(Calibration::Result result)
    {
        switch (result) {
            case Calibration::RESULT_NONE:
                return "NONE";
            case Calibration::RESULT_OK:
                return "OK";
            case Calibration::RESULT_SAVE_FAILED:
                return "SAVE_FAILED";
            case Calibration::RESULT_NO_SAMPLES:
                return "NO_SAMPLES";
            case Calibration::RESULT_UNSTABLE:
                return "UNSTABLE";
            case Calibration::RESULT_WEAK_MOMENT:
                return "WEAK_MOMENT";
            case Calibration::RESULT_AT_LIMIT:
                return "AT_LIMIT";
        }
        return "UNKNOWN_RESULT";
    }
}

namespace {
    // Replies are queued on the CDC endpoint; allow USB time to transmit them before the chip resets.
    void rebootAfterReply(Adafruit_USBD_CDC& serial)
    {
        serial.flush();
        delay(100);
        rp2040.reboot();
    }
}

SerialCommandController::SerialCommandController(StateMachine& state_machine, DipoleModel& dipole_model,
                                                 const DiagnosticSnapshot& diagnostics, const HIDController& hid_controller,
                                                 void (*wake_device)())
: m_state_machine(state_machine)
, m_dipole_model(dipole_model)
, m_diagnostics(diagnostics)
, m_hid_controller(hid_controller)
, m_wake_device(wake_device)
{
}

void SerialCommandController::wakeIfAsleep()
{
    if (m_state_machine.get_state() == StateMachine::State::SLEEP) {
        m_wake_device();
    }
}

void SerialCommandController::begin()
{
    const bool usb_was_mounted = TinyUSBDevice.mounted();
    if (usb_was_mounted) {
        TinyUSBDevice.detach();
    }

    m_serial.begin(115200);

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
                sendError("MALFORMED_REQUEST");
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

    char* context = nullptr;
    char* command_name = strtok_r(command, " \t", &context);
    char* argument = strtok_r(nullptr, " \t", &context);
    char* extra_argument = strtok_r(nullptr, " \t", &context);
    if (command_name == nullptr) {
        sendError("MALFORMED_REQUEST");
        return;
    }

    if (strcmp(command_name, "HELLO") == 0) {
        if (argument != nullptr || extra_argument != nullptr) {
            sendError("INVALID_ARGUMENT");
            return;
        }
        m_serial.print("OK PROTOCOL_VERSION=");
        m_serial.println(PROTOCOL_VERSION);
        return;
    }

    if (strcmp(command_name, "IDENTIFY") == 0) {
        if (argument != nullptr || extra_argument != nullptr) {
            sendError("INVALID_ARGUMENT");
            return;
        }
        m_serial.print("OK DEVICE=CADMOUSE_MK2 PROTOCOL_VERSION=");
        m_serial.println(PROTOCOL_VERSION);
        return;
    }

    if (strcmp(command_name, "GET_SETTINGS") == 0) {
        if (argument != nullptr || extra_argument != nullptr) {
            sendError("INVALID_ARGUMENT");
            return;
        }
        sendSettings();
        return;
    }

    if (strcmp(command_name, "GET_PARAMETER") == 0) {
        if (argument == nullptr || extra_argument != nullptr) {
            sendError("INVALID_ARGUMENT");
            return;
        }
        RuntimeSettingsParameter::Key key;
        if (!RuntimeSettingsParameter::parseKey(argument, strlen(argument), key)) {
            char details[COMMAND_BUFFER_SIZE];
            snprintf(details, sizeof(details), "name=%s", argument);
            sendError("UNKNOWN_KEY", details);
            return;
        }
        sendParameter(key);
        return;
    }

    const bool try_only = strcmp(command_name, "TRY_PARAMETER") == 0;
    if (try_only || strcmp(command_name, "SET_PARAMETER") == 0) {
        if (argument == nullptr || extra_argument != nullptr) {
            sendError("INVALID_ARGUMENT");
            return;
        }

        RuntimeSettingsParameter::Value parsed{};
        const RuntimeSettingsParameter::ParseResult parse_result = RuntimeSettingsParameter::parseAssignment(argument, parsed);
        if (parse_result == RuntimeSettingsParameter::ParseResult::UNKNOWN_KEY) {
            char details[COMMAND_BUFFER_SIZE];
            snprintf(details, sizeof(details), "name=%s", argument);
            sendError("UNKNOWN_KEY", details);
            return;
        }
        if (parse_result == RuntimeSettingsParameter::ParseResult::INVALID_SYNTAX) {
            sendError("MALFORMED_REQUEST");
            return;
        }
        if (parse_result == RuntimeSettingsParameter::ParseResult::INVALID_VALUE) {
            sendError("INVALID_VALUE", argument);
            return;
        }

        // Trials are limited to capture mode, where the device does not move the pointer and
        // leaving it reboots, which discards them.
        if (try_only && !CaptureMode::active()) {
            sendError("REJECTED");
            return;
        }

        RuntimeSettings& settings = RuntimeSettings::instance();
        const RuntimeSettings::SetResult result = try_only ? settings.tryParameter(parsed.key, parsed.raw_value)
                                                           : settings.setParameter(parsed.key, parsed.raw_value);
        if (result == RuntimeSettings::SetResult::INVALID_VALUE) {
            sendError("INVALID_VALUE", argument);
            return;
        }
        if (result == RuntimeSettings::SetResult::APPLIED_NOT_SAVED) {
            sendError("APPLIED_NOT_SAVED", argument);
            return;
        }
        if (result == RuntimeSettings::SetResult::UNKNOWN_KEY) {
            sendError("UNKNOWN_KEY");
            return;
        }

        if (try_only) {
            // sendParameter() reports saved values, so echo the tried one.
            m_serial.print("OK ");
            m_serial.print(RuntimeSettingsParameter::name(parsed.key));
            m_serial.print('=');
            print_parameter_value(m_serial, parsed.type, parsed.raw_value);
            m_serial.println();
            return;
        }

        sendParameter(parsed.key);
        return;
    }

    if (strcmp(command_name, "START_CALIBRATION") == 0) {
        if (argument != nullptr || extra_argument != nullptr) {
            sendError("INVALID_ARGUMENT");
            return;
        }
        startCalibration();
        return;
    }

    if (strcmp(command_name, "GET_CALIBRATION_STATUS") == 0) {
        if (argument != nullptr || extra_argument != nullptr) {
            sendError("INVALID_ARGUMENT");
            return;
        }
        sendCalibrationStatus();
        return;
    }

    if (strcmp(command_name, "GET_CALIBRATION_DATA") == 0) {
        if (argument != nullptr || extra_argument != nullptr) {
            sendError("INVALID_ARGUMENT");
            return;
        }
        sendCalibrationData();
        return;
    }

    if (strcmp(command_name, "GET_CAPTURE_STATUS") == 0) {
        if (argument != nullptr || extra_argument != nullptr) {
            sendError("INVALID_ARGUMENT");
            return;
        }
        m_serial.print("OK mode=");
        m_serial.println(CaptureMode::active() ? "CAPTURE" : "NORMAL");
        return;
    }

    if (strcmp(command_name, "ENTER_CAPTURE_MODE") == 0) {
        if (argument != nullptr || extra_argument != nullptr) {
            sendError("INVALID_ARGUMENT");
            return;
        }
        // Sleep is accepted too: the reboot wakes the device. Boot, calibration and sensor errors are not
        // interrupted.
        const StateMachine::State state = m_state_machine.get_state();
        if (state != StateMachine::State::RUNNING && state != StateMachine::State::RUNNING_WITHOUT_CALIBRATION && state != StateMachine::State::SLEEP) {
            sendError("REJECTED");
            return;
        }
        // The request is consumed by the next boot, so a later reset returns to normal mode.
        CaptureMode::requestRebootIntoCapture();
        m_serial.println("OK mode=CAPTURE rebooting");
        rebootAfterReply(m_serial);
        return;
    }

    if (strcmp(command_name, "EXIT_CAPTURE_MODE") == 0) {
        if (argument != nullptr || extra_argument != nullptr) {
            sendError("INVALID_ARGUMENT");
            return;
        }
        if (!CaptureMode::active()) {
            m_serial.println("OK mode=NORMAL");
            return;
        }
        // No request is stored, so the reboot starts in normal mode.
        m_serial.println("OK mode=NORMAL rebooting");
        rebootAfterReply(m_serial);
        return;
    }

    if (strcmp(command_name, "GET_SENSOR_DATA") == 0 || strcmp(command_name, "GET_HID_DATA") == 0) {
        if (argument != nullptr || extra_argument != nullptr) {
            sendError("INVALID_ARGUMENT");
            return;
        }
        if (strcmp(command_name, "GET_SENSOR_DATA") == 0) {
            sendSensorData();
        }
        else {
            sendHidData();
        }
        return;
    }

    if (strcmp(command_name, "CLEAR_CALIBRATION") == 0) {
        if (argument == nullptr || strcmp(argument, "CONFIRM") != 0 || extra_argument != nullptr) {
            sendError("CONFIRMATION_REQUIRED", "example=CLEAR_CALIBRATION CONFIRM");
            return;
        }
        wakeIfAsleep();
        sendMaintenanceOutcome(command_name, SystemMaintenance::clearCalibration(m_state_machine));
        return;
    }

    if (strcmp(command_name, "RESET_RUNTIME_DEFAULTS") == 0) {
        if (argument != nullptr || extra_argument != nullptr) {
            sendError("INVALID_ARGUMENT");
            return;
        }
        sendMaintenanceOutcome(command_name, SystemMaintenance::resetRuntimeDefaults(m_state_machine));
        return;
    }

    if (strcmp(command_name, "FORMAT_KEEP_SETTINGS") == 0 || strcmp(command_name, "FACTORY_RESET") == 0) {
        if (argument == nullptr || strcmp(argument, "CONFIRM") != 0 || extra_argument != nullptr) {
            sendError("CONFIRMATION_REQUIRED", strcmp(command_name, "FORMAT_KEEP_SETTINGS") == 0 ? "example=FORMAT_KEEP_SETTINGS CONFIRM" : "example=FACTORY_RESET CONFIRM");
            return;
        }
        wakeIfAsleep();
        const SystemMaintenance::Outcome outcome = strcmp(command_name, "FORMAT_KEEP_SETTINGS") == 0 ? SystemMaintenance::formatKeepSettings(m_state_machine) : SystemMaintenance::factoryReset(m_state_machine);
        sendMaintenanceOutcome(command_name, outcome);
        return;
    }

    char details[COMMAND_BUFFER_SIZE];
    snprintf(details, sizeof(details), "name=%s", command_name);
    sendError("UNKNOWN_COMMAND", details);
}

void SerialCommandController::sendError(const char* code, const char* details)
{
    SERIAL_COMMAND_LOG_PRINT("SerialCommandController: error ");
    SERIAL_COMMAND_LOG_PRINTLN(code);

    m_serial.print("ERR ");
    m_serial.print(code);
    if (details != nullptr) {
        m_serial.print(' ');
        m_serial.print(details);
    }
    m_serial.println();
}

void SerialCommandController::sendSettings()
{
    const RuntimeSettings& settings = RuntimeSettings::instance();
    static constexpr RuntimeSettingsParameter::Key KEYS[] = {
      RuntimeSettingsParameter::Key::BRIGHTNESS,
      RuntimeSettingsParameter::Key::INPUT_GLOW_EFFECT,
      RuntimeSettingsParameter::Key::INPUT_GLOW_USE_AXIS_COLORS,
      RuntimeSettingsParameter::Key::MASTER_ENABLED,
      RuntimeSettingsParameter::Key::STATUS_DIM_BRIGHTNESS,
      RuntimeSettingsParameter::Key::RUNNING_COLOR,
      RuntimeSettingsParameter::Key::RUNNING_WITHOUT_CALIBRATION_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_X_POS_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_X_NEG_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_Y_POS_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_Y_NEG_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_Z_POS_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_Z_NEG_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_RX_POS_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_RX_NEG_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_RY_POS_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_RY_NEG_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_RZ_POS_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_RZ_NEG_COLOR,
      RuntimeSettingsParameter::Key::INPUT_GLOW_MIN_BRIGHTNESS,
      RuntimeSettingsParameter::Key::INPUT_GLOW_MAX_BRIGHTNESS,
      RuntimeSettingsParameter::Key::TRANSLATION_X_MAX,
      RuntimeSettingsParameter::Key::TRANSLATION_X_MIN,
      RuntimeSettingsParameter::Key::TRANSLATION_Y_MAX,
      RuntimeSettingsParameter::Key::TRANSLATION_Y_MIN,
      RuntimeSettingsParameter::Key::TRANSLATION_Z_MAX,
      RuntimeSettingsParameter::Key::TRANSLATION_Z_MIN,
      RuntimeSettingsParameter::Key::ROTATION_X_MAX,
      RuntimeSettingsParameter::Key::ROTATION_X_MIN,
      RuntimeSettingsParameter::Key::ROTATION_Y_MAX,
      RuntimeSettingsParameter::Key::ROTATION_Y_MIN,
      RuntimeSettingsParameter::Key::ROTATION_Z_MAX,
      RuntimeSettingsParameter::Key::ROTATION_Z_MIN,
      RuntimeSettingsParameter::Key::TRANSLATION_DEADZONE,
      RuntimeSettingsParameter::Key::ROTATION_DEADZONE,
      RuntimeSettingsParameter::Key::ISOLATION_CURVE_POWER,
      RuntimeSettingsParameter::Key::RESPONSE_CURVE,
      RuntimeSettingsParameter::Key::EKF_PROCESS_NOISE,
      RuntimeSettingsParameter::Key::EKF_SENSOR_NOISE,
      RuntimeSettingsParameter::Key::INACTIVITY_TIMEOUT_MS,
      RuntimeSettingsParameter::Key::AXIS_OUTPUT_LIMIT,
    };

    m_serial.print("OK");
    for (RuntimeSettingsParameter::Key key : KEYS) {
        uint32_t value = 0;
        if (!settings.getParameter(key, value)) {
            continue;
        }
        m_serial.print(' ');
        m_serial.print(RuntimeSettingsParameter::name(key));
        m_serial.print('=');
        print_parameter_value(m_serial, RuntimeSettingsParameter::type(key), value);
    }
    m_serial.println();
}

void SerialCommandController::sendParameter(RuntimeSettingsParameter::Key key)
{
    uint32_t value = 0;
    if (!RuntimeSettings::instance().getParameter(key, value)) {
        sendError("UNKNOWN_KEY");
        return;
    }
    m_serial.print("OK ");
    m_serial.print(RuntimeSettingsParameter::name(key));
    m_serial.print('=');
    print_parameter_value(m_serial, RuntimeSettingsParameter::type(key), value);
    m_serial.println();
}

void SerialCommandController::sendCalibrationStatus()
{
    m_serial.print("OK state=");
    m_serial.print(m_state_machine.get_state_name());
    m_serial.print(" load_state=");
    m_serial.print(calibration_load_state_name(m_state_machine.get_calibration_load_state()));
    m_serial.print(" samples=");
    m_serial.print(Calibration::get_sample_count());
    m_serial.print(" target_samples=");
    m_serial.print(CALIBRATION_SAMPLE_COUNT);

    const Calibration::Result result = Calibration::get_last_result();
    uint16_t limits = Calibration::get_rejected_limits();
    if (result != Calibration::RESULT_AT_LIMIT) {
        float magnetic_moments[3];
        float offsets[6];
        m_dipole_model.get_magnetic_moments(magnetic_moments);
        m_dipole_model.get_offsets(offsets);
        limits = Calibration::limits_at_bounds(magnetic_moments, offsets);
    }
    char limit_names[64];
    CalibrationLimits::format(limits, limit_names, sizeof(limit_names));
    m_serial.print(" last_result=");
    m_serial.print(calibration_result_name(result));
    m_serial.print(" at_limit=");
    m_serial.println(limit_names);
}

void SerialCommandController::startCalibration()
{
    wakeIfAsleep();
    const StateMachine::State state = m_state_machine.get_state();
    if (state != StateMachine::State::RUNNING && state != StateMachine::State::RUNNING_WITHOUT_CALIBRATION) {
        sendError("REJECTED");
        return;
    }

    m_state_machine.enter_CALIBRATE_COLLECT();
    m_serial.print("OK state=");
    m_serial.println(m_state_machine.get_state_name());
}

void SerialCommandController::sendCalibrationData()
{
    float magnetic_moments[3];
    float offsets[6];
    m_dipole_model.get_magnetic_moments(magnetic_moments);
    m_dipole_model.get_offsets(offsets);

    m_serial.print("OK moment_1=");
    m_serial.print(magnetic_moments[0], 8);
    m_serial.print(" moment_2=");
    m_serial.print(magnetic_moments[1], 8);
    m_serial.print(" moment_3=");
    m_serial.print(magnetic_moments[2], 8);
    m_serial.print(" offset_x=");
    m_serial.print(offsets[0], 8);
    m_serial.print(" offset_y=");
    m_serial.print(offsets[1], 8);
    m_serial.print(" offset_z=");
    m_serial.print(offsets[2], 8);
    m_serial.print(" offset_rx=");
    m_serial.print(offsets[3], 8);
    m_serial.print(" offset_ry=");
    m_serial.print(offsets[4], 8);
    m_serial.print(" offset_rz=");
    m_serial.print(offsets[5], 8);
    m_serial.println();
}

void SerialCommandController::sendSensorData()
{
    const DiagnosticSnapshot::Sensors& sensors = m_diagnostics.sensors();
    const uint32_t now = millis();
    if (!sensors.has_sample) {
        m_serial.print("ERR NO_DATA state=");
        m_serial.print(m_state_machine.get_state_name());
        if (sensors.has_read) {
            m_serial.print(" sensor_status=");
            m_serial.print(sensors.status);
            m_serial.print(" read_age_ms=");
            m_serial.print(now - sensors.read_time_ms);
        }
        m_serial.println();
        return;
    }

    static const char* const names[] = {
        "s1_x", "s1_y", "s1_z", "s2_x", "s2_y", "s2_z", "s3_x", "s3_y", "s3_z"
    };
    m_serial.print("OK state=");
    m_serial.print(m_state_machine.get_state_name());
    m_serial.print(" sample_age_ms=");
    m_serial.print(now - sensors.sample_time_ms);
    m_serial.print(" read_age_ms=");
    m_serial.print(now - sensors.read_time_ms);
    m_serial.print(" sensor_status=");
    m_serial.print(sensors.status);
    for (int i = 0; i < 9; ++i) {
        m_serial.print(' ');
        m_serial.print(names[i]);
        m_serial.print('=');
        m_serial.print(sensors.values[i], 6);
    }
    m_serial.println();
}

void SerialCommandController::sendHidData()
{
    const DiagnosticSnapshot::Filtered& filtered = m_diagnostics.filtered();
    if (!filtered.valid) {
        m_serial.print("ERR NO_DATA state=");
        m_serial.println(m_state_machine.get_state_name());
        return;
    }

    const uint32_t now = millis();
    static const char* const names[] = {"filtered_x", "filtered_y", "filtered_z", "filtered_rx", "filtered_ry", "filtered_rz"};
    m_serial.print("OK state=");
    m_serial.print(m_state_machine.get_state_name());
    m_serial.print(" filtered_age_ms=");
    m_serial.print(now - filtered.sample_time_ms);
    for (int i = 0; i < 6; ++i) {
        m_serial.print(' ');
        m_serial.print(names[i]);
        m_serial.print('=');
        m_serial.print(filtered.values[i], 6);
    }

    HIDController::ReportAxes axes{};
    uint32_t report_time_ms = 0;
    const bool has_report = m_hid_controller.getLastAxisReport(axes, report_time_ms);
    m_serial.print(" hid_valid=");
    m_serial.print(has_report ? 1 : 0);
    if (has_report) {
        m_serial.print(" hid_age_ms=");
        m_serial.print(now - report_time_ms);
        m_serial.print(" hid_x=");
        m_serial.print(axes.x);
        m_serial.print(" hid_y=");
        m_serial.print(axes.y);
        m_serial.print(" hid_z=");
        m_serial.print(axes.z);
        m_serial.print(" hid_rx=");
        m_serial.print(axes.rx);
        m_serial.print(" hid_ry=");
        m_serial.print(axes.ry);
        m_serial.print(" hid_rz=");
        m_serial.print(axes.rz);
    }
    m_serial.println();
}

void SerialCommandController::sendMaintenanceOutcome(const char* action, const SystemMaintenance::Outcome& outcome)
{
    if (outcome.succeeded()) {
        m_serial.print("OK ");
    }
    else {
        m_serial.print("ERR ");
        m_serial.print(outcome.error_code);
        m_serial.print(' ');
    }
    m_serial.print(action);
    m_serial.print(" filesystem=");
    m_serial.print(outcome.filesystem_ready ? "ready" : "unavailable");
    m_serial.print(" calibration=");
    m_serial.print(outcome.calibration_reset ? "reset" : "unchanged");
    m_serial.print(" settings=");
    if (!outcome.settings_changed) {
        m_serial.print("unchanged");
    }
    else {
        m_serial.print(outcome.settings_persisted ? "persisted" : "ram_only");
    }
    m_serial.println();
}