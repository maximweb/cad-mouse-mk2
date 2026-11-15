#include "system_maintenance.h"

#include "filesystem_manager.h"
#include "runtime_settings.h"
#include "state_machine.h"

namespace {
    bool isBusy(StateMachine& state_machine)
    {
        const StateMachine::State state = state_machine.get_state();
        return state != StateMachine::State::RUNNING && state != StateMachine::State::RUNNING_WITHOUT_CALIBRATION;
    }

    SystemMaintenance::Outcome busyOutcome()
    {
        SystemMaintenance::Outcome outcome{};
        outcome.error_code = "BUSY";
        outcome.filesystem_ready = FilesystemManager::isReady();
        return outcome;
    }
}

SystemMaintenance::Outcome SystemMaintenance::clearCalibration(StateMachine& state_machine)
{
    if (isBusy(state_machine)) {
        return busyOutcome();
    }

    Outcome outcome{};
    outcome.filesystem_ready = FilesystemManager::isReady();
    if (!state_machine.reset_calibration()) {
        outcome.error_code = "CALIBRATION_RESET_FAILED";
        return outcome;
    }
    outcome.calibration_reset = true;
    return outcome;
}

SystemMaintenance::Outcome SystemMaintenance::resetRuntimeDefaults(StateMachine& state_machine)
{
    const StateMachine::State state = state_machine.get_state();
    if (state == StateMachine::State::CALIBRATE_COLLECT || state == StateMachine::State::CALIBRATE_COMPUTE) {
        return busyOutcome();
    }

    Outcome outcome{};
    outcome.filesystem_ready = FilesystemManager::isReady();
    outcome.settings_changed = true;
    outcome.settings_persisted = RuntimeSettings::instance().resetToDefaults();
    if (!outcome.settings_persisted) {
        outcome.error_code = "APPLIED_NOT_SAVED";
    }
    return outcome;
}

SystemMaintenance::Outcome SystemMaintenance::formatKeepSettings(StateMachine& state_machine)
{
    if (isBusy(state_machine)) {
        return busyOutcome();
    }

    RuntimeSettings& settings = RuntimeSettings::instance();
    const RuntimeSettings::RuntimeConfig saved_settings = settings.snapshot();
    Outcome outcome{};
    if (!FilesystemManager::format()) {
        outcome.error_code = "FILESYSTEM_FORMAT_FAILED";
        outcome.filesystem_ready = FilesystemManager::isReady();
        return outcome;
    }

    outcome.filesystem_ready = true;
    outcome.calibration_reset = state_machine.reset_calibration();
    outcome.settings_changed = true;
    outcome.settings_persisted = settings.saveSnapshot(saved_settings);
    if (!outcome.calibration_reset || !outcome.settings_persisted) {
        outcome.error_code = "PARTIAL_FAILURE";
    }
    return outcome;
}

SystemMaintenance::Outcome SystemMaintenance::factoryReset(StateMachine& state_machine)
{
    if (isBusy(state_machine)) {
        return busyOutcome();
    }

    Outcome outcome{};
    if (!FilesystemManager::format()) {
        outcome.error_code = "FILESYSTEM_FORMAT_FAILED";
        outcome.filesystem_ready = FilesystemManager::isReady();
        return outcome;
    }

    outcome.filesystem_ready = true;
    outcome.calibration_reset = state_machine.reset_calibration();
    outcome.settings_changed = true;
    outcome.settings_persisted = RuntimeSettings::instance().resetToDefaults();
    if (!outcome.calibration_reset || !outcome.settings_persisted) {
        outcome.error_code = "PARTIAL_FAILURE";
    }
    return outcome;
}