#pragma once

class StateMachine;

namespace SystemMaintenance {
    struct Outcome {
        const char* error_code{nullptr};
        bool filesystem_ready{false};
        bool calibration_reset{false};
        bool settings_changed{false};
        bool settings_persisted{false};

        bool succeeded() const { return error_code == nullptr; }
    };

    Outcome clearCalibration(StateMachine& state_machine);
    Outcome resetRuntimeDefaults(StateMachine& state_machine);
    Outcome formatKeepSettings(StateMachine& state_machine);
    Outcome factoryReset(StateMachine& state_machine);
}