#pragma once

#include <Adafruit_TinyUSB.h>
#include <Arduino.h>

#include "runtime_settings_parameter.h"
#include "system_maintenance.h"

class DipoleModel;
class DiagnosticSnapshot;
class HIDController;
class StateMachine;

/**
 * CDC interface that advertises itself to hosts as "Settings CLI".
 *
 * @note begin() assigns the default interface name and builds the descriptor in one step, so a later
 * setStringDescriptor() call has no effect. The name is replaced while the descriptor is being built.
 */
class SettingsCdc : public Adafruit_USBD_CDC {
public:
    uint16_t getInterfaceDescriptor(uint8_t itfnum, uint8_t* buf, uint16_t bufsize) override
    {
        // A null buffer only queries the length; each call here would use up a string slot.
        if (buf) {
            setStringDescriptor("Settings CLI");
        }
        return Adafruit_USBD_CDC::getInterfaceDescriptor(itfnum, buf, bufsize);
    }
};

class SerialCommandController {
public:
    static constexpr uint8_t PROTOCOL_VERSION = 1;

    /**
     * @param wake_device Brings a sleeping device back to running before a command that needs that.
     *                    Called on the core that runs task().
     */
    SerialCommandController(StateMachine& state_machine, DipoleModel& dipole_model,
                            const DiagnosticSnapshot& diagnostics, const HIDController& hid_controller,
                            void (*wake_device)());
    void begin();
    void task();

private:
    static constexpr size_t COMMAND_BUFFER_SIZE = 96;

    SettingsCdc m_serial;
    StateMachine& m_state_machine;
    DipoleModel& m_dipole_model;
    const DiagnosticSnapshot& m_diagnostics;
    const HIDController& m_hid_controller;
    void (*m_wake_device)();
    char m_command_buffer[COMMAND_BUFFER_SIZE]{};
    size_t m_command_length{0};
    bool m_command_overflow{false};

    void processCommand(char* command);
    void sendError(const char* code, const char* details = nullptr);
    void sendSettings();
    void sendParameter(RuntimeSettingsParameter::Key key);
    void wakeIfAsleep();
    void startCalibration();
    void sendCalibrationStatus();
    void sendCalibrationData();
    void sendSensorData();
    void sendHidData();
    void sendMaintenanceOutcome(const char* action, const SystemMaintenance::Outcome& outcome);
};