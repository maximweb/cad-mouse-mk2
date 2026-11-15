#pragma once

#include <Adafruit_TinyUSB.h>
#include <Arduino.h>

#include "runtime_settings_parameter.h"
#include "system_maintenance.h"

class DipoleModel;
class StateMachine;

class SerialCommandController {
public:
    static constexpr uint8_t PROTOCOL_VERSION = 1;

    SerialCommandController(StateMachine& state_machine, DipoleModel& dipole_model);
    void begin();
    void task();

private:
    static constexpr size_t COMMAND_BUFFER_SIZE = 96;

    Adafruit_USBD_CDC m_serial;
    StateMachine& m_state_machine;
    DipoleModel& m_dipole_model;
    char m_command_buffer[COMMAND_BUFFER_SIZE]{};
    size_t m_command_length{0};
    bool m_command_overflow{false};

    void processCommand(char* command);
    void sendError(const char* code, const char* details = nullptr);
    void sendSettings();
    void sendParameter(RuntimeSettingsParameter::Key key);
    void startCalibration();
    void sendCalibrationStatus();
    void sendCalibrationData();
    void sendMaintenanceOutcome(const char* action, const SystemMaintenance::Outcome& outcome);
};