#include "runtime_settings.h"

#include "filesystem_manager.h"
#include "runtime_settings_record.h"
#include <LittleFS.h>

namespace {
    constexpr char SETTINGS_PATH[] = "/runtime_settings.bin";
    constexpr size_t SETTINGS_FILE_SIZE = RuntimeSettingsRecord::FILE_SIZE;
    constexpr uint32_t SAVE_DELAY_MS = 500;

    float floatFromBits(uint32_t bits)
    {
        float value;
        memcpy(&value, &bits, sizeof(value));
        return value;
    }

    uint32_t floatToBits(float value)
    {
        uint32_t bits;
        memcpy(&bits, &value, sizeof(bits));
        return bits;
    }
}

RuntimeSettings& RuntimeSettings::instance()
{
    static RuntimeSettings settings;
    return settings;
}

bool RuntimeSettings::begin()
{
    m_config = RuntimeConfig{};
    m_dirty = false;
    m_save_error_logged = false;

    if (!FilesystemManager::isReady()) {
        return false;
    }

    if (!LittleFS.exists(SETTINGS_PATH)) {
        m_dirty = true;
        return save();
    }

    if (!load()) {
        Serial.println("Runtime settings file is invalid or unsupported; keeping config.h defaults without overwriting it.");
        return false;
    }

    return true;
}

void RuntimeSettings::task()
{
    if (!FilesystemManager::isReady() || !m_dirty || millis() - m_last_change_time_ms < SAVE_DELAY_MS) {
        return;
    }

    if (save()) {
        m_save_error_logged = false;
    }
    else if (!m_save_error_logged) {
        Serial.println("Failed to persist runtime settings.");
        m_save_error_logged = true;
    }
}

RuntimeSettings::RuntimeConfig RuntimeSettings::snapshot() const
{
    return m_config;
}

bool RuntimeSettings::resetToDefaults()
{
    return saveSnapshot(RuntimeConfig{});
}

bool RuntimeSettings::saveSnapshot(const RuntimeConfig& config)
{
    m_config = config;
    mark_dirty();
    const bool saved = save();
    m_save_error_logged = !saved;
    return saved;
}

uint8_t RuntimeSettings::ledBrightness() const
{
    return m_config.led_brightness;
}

bool RuntimeSettings::inputGlowEnabled() const
{
    return m_config.input_glow_enabled;
}

bool RuntimeSettings::ledMasterEnabled() const
{
    return m_config.led_master_enabled;
}

uint8_t RuntimeSettings::ledStatusDimBrightness() const
{
    return m_config.led_status_dim_brightness;
}

uint32_t RuntimeSettings::ledRunningColor() const
{
    return m_config.led_running_color;
}

uint32_t RuntimeSettings::ledRunningWithoutCalibrationColor() const
{
    return m_config.led_running_without_calibration_color;
}

uint32_t RuntimeSettings::ledInputGlowColor() const
{
    return m_config.led_input_glow_color;
}

uint8_t RuntimeSettings::ledInputGlowMinBrightness() const
{
    return m_config.led_input_glow_min_brightness;
}

uint8_t RuntimeSettings::ledInputGlowMaxBrightness() const
{
    return m_config.led_input_glow_max_brightness;
}

bool RuntimeSettings::getParameter(RuntimeSettingsParameter::Key key, uint32_t& value) const
{
    switch (key) {
        case RuntimeSettingsParameter::Key::BRIGHTNESS:
            value = m_config.led_brightness;
            return true;
        case RuntimeSettingsParameter::Key::INPUT_GLOW_EFFECT:
            value = m_config.input_glow_enabled ? 1 : 0;
            return true;
        case RuntimeSettingsParameter::Key::MASTER_ENABLED:
            value = m_config.led_master_enabled ? 1 : 0;
            return true;
        case RuntimeSettingsParameter::Key::STATUS_DIM_BRIGHTNESS:
            value = m_config.led_status_dim_brightness;
            return true;
        case RuntimeSettingsParameter::Key::RUNNING_COLOR:
            value = m_config.led_running_color;
            return true;
        case RuntimeSettingsParameter::Key::RUNNING_WITHOUT_CALIBRATION_COLOR:
            value = m_config.led_running_without_calibration_color;
            return true;
        case RuntimeSettingsParameter::Key::INPUT_GLOW_COLOR:
            value = m_config.led_input_glow_color;
            return true;
        case RuntimeSettingsParameter::Key::INPUT_GLOW_MIN_BRIGHTNESS:
            value = m_config.led_input_glow_min_brightness;
            return true;
        case RuntimeSettingsParameter::Key::INPUT_GLOW_MAX_BRIGHTNESS:
            value = m_config.led_input_glow_max_brightness;
            return true;
        case RuntimeSettingsParameter::Key::TRANSLATION_X_MAX:
            value = floatToBits(m_config.normalization_x_max);
            return true;
        case RuntimeSettingsParameter::Key::TRANSLATION_X_MIN:
            value = floatToBits(m_config.normalization_x_min);
            return true;
        case RuntimeSettingsParameter::Key::TRANSLATION_Y_MAX:
            value = floatToBits(m_config.normalization_y_max);
            return true;
        case RuntimeSettingsParameter::Key::TRANSLATION_Y_MIN:
            value = floatToBits(m_config.normalization_y_min);
            return true;
        case RuntimeSettingsParameter::Key::TRANSLATION_Z_MAX:
            value = floatToBits(m_config.normalization_z_max);
            return true;
        case RuntimeSettingsParameter::Key::TRANSLATION_Z_MIN:
            value = floatToBits(m_config.normalization_z_min);
            return true;
        case RuntimeSettingsParameter::Key::ROTATION_X_MAX:
            value = floatToBits(m_config.normalization_rx_max);
            return true;
        case RuntimeSettingsParameter::Key::ROTATION_X_MIN:
            value = floatToBits(m_config.normalization_rx_min);
            return true;
        case RuntimeSettingsParameter::Key::ROTATION_Y_MAX:
            value = floatToBits(m_config.normalization_ry_max);
            return true;
        case RuntimeSettingsParameter::Key::ROTATION_Y_MIN:
            value = floatToBits(m_config.normalization_ry_min);
            return true;
        case RuntimeSettingsParameter::Key::ROTATION_Z_MAX:
            value = floatToBits(m_config.normalization_rz_max);
            return true;
        case RuntimeSettingsParameter::Key::ROTATION_Z_MIN:
            value = floatToBits(m_config.normalization_rz_min);
            return true;
        case RuntimeSettingsParameter::Key::TRANSLATION_DEADZONE:
            value = floatToBits(m_config.deadzone_translation_threshold);
            return true;
        case RuntimeSettingsParameter::Key::ROTATION_DEADZONE:
            value = floatToBits(m_config.deadzone_rotation_threshold);
            return true;
        case RuntimeSettingsParameter::Key::ISOLATION_CURVE_POWER:
            value = floatToBits(m_config.isolation_power);
            return true;
        case RuntimeSettingsParameter::Key::EKF_PROCESS_NOISE:
            value = floatToBits(m_config.ekf_process_noise_std);
            return true;
        case RuntimeSettingsParameter::Key::EKF_SENSOR_NOISE:
            value = floatToBits(m_config.ekf_sensor_noise_std);
            return true;
        case RuntimeSettingsParameter::Key::INACTIVITY_TIMEOUT_MS:
            value = m_config.running_state_inactivity_timeout_ms;
            return true;
        case RuntimeSettingsParameter::Key::AXIS_OUTPUT_LIMIT:
            value = m_config.axis_limit;
            return true;
    }
    return false;
}

RuntimeSettings::SetResult RuntimeSettings::setParameter(RuntimeSettingsParameter::Key key, uint32_t value)
{
    const RuntimeSettingsParameter::Type value_type = RuntimeSettingsParameter::type(key);
    if ((value_type == RuntimeSettingsParameter::Type::BOOLEAN && value > 1) || (value_type == RuntimeSettingsParameter::Type::UINT8 && value > UINT8_MAX) || (value_type == RuntimeSettingsParameter::Type::RGB24 && value > 0xFFFFFF)) {
        return SetResult::INVALID_VALUE;
    }
    if (value_type == RuntimeSettingsParameter::Type::FLOAT32 && !RuntimeSettingsParameter::isValidFloatParameter(key, floatFromBits(value))) {
        return SetResult::INVALID_VALUE;
    }
    if (value_type == RuntimeSettingsParameter::Type::UINT32 && !RuntimeSettingsParameter::isValidUint32Parameter(key, value)) {
        return SetResult::INVALID_VALUE;
    }
    if (value_type == RuntimeSettingsParameter::Type::UINT16 && !RuntimeSettingsParameter::isValidUint16Parameter(key, static_cast<uint16_t>(value))) {
        return SetResult::INVALID_VALUE;
    }

    RuntimeConfig candidate = m_config;
    switch (key) {
        case RuntimeSettingsParameter::Key::BRIGHTNESS:
            candidate.led_brightness = static_cast<uint8_t>(value);
            break;
        case RuntimeSettingsParameter::Key::INPUT_GLOW_EFFECT:
            candidate.input_glow_enabled = value != 0;
            break;
        case RuntimeSettingsParameter::Key::MASTER_ENABLED:
            candidate.led_master_enabled = value != 0;
            break;
        case RuntimeSettingsParameter::Key::STATUS_DIM_BRIGHTNESS:
            candidate.led_status_dim_brightness = static_cast<uint8_t>(value);
            break;
        case RuntimeSettingsParameter::Key::RUNNING_COLOR:
            candidate.led_running_color = value;
            break;
        case RuntimeSettingsParameter::Key::RUNNING_WITHOUT_CALIBRATION_COLOR:
            candidate.led_running_without_calibration_color = value;
            break;
        case RuntimeSettingsParameter::Key::INPUT_GLOW_COLOR:
            candidate.led_input_glow_color = value;
            break;
        case RuntimeSettingsParameter::Key::INPUT_GLOW_MIN_BRIGHTNESS:
            candidate.led_input_glow_min_brightness = static_cast<uint8_t>(value);
            break;
        case RuntimeSettingsParameter::Key::INPUT_GLOW_MAX_BRIGHTNESS:
            candidate.led_input_glow_max_brightness = static_cast<uint8_t>(value);
            break;
        case RuntimeSettingsParameter::Key::TRANSLATION_X_MAX:
            candidate.normalization_x_max = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::TRANSLATION_X_MIN:
            candidate.normalization_x_min = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::TRANSLATION_Y_MAX:
            candidate.normalization_y_max = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::TRANSLATION_Y_MIN:
            candidate.normalization_y_min = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::TRANSLATION_Z_MAX:
            candidate.normalization_z_max = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::TRANSLATION_Z_MIN:
            candidate.normalization_z_min = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::ROTATION_X_MAX:
            candidate.normalization_rx_max = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::ROTATION_X_MIN:
            candidate.normalization_rx_min = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::ROTATION_Y_MAX:
            candidate.normalization_ry_max = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::ROTATION_Y_MIN:
            candidate.normalization_ry_min = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::ROTATION_Z_MAX:
            candidate.normalization_rz_max = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::ROTATION_Z_MIN:
            candidate.normalization_rz_min = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::TRANSLATION_DEADZONE:
            candidate.deadzone_translation_threshold = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::ROTATION_DEADZONE:
            candidate.deadzone_rotation_threshold = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::ISOLATION_CURVE_POWER:
            candidate.isolation_power = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::EKF_PROCESS_NOISE:
            candidate.ekf_process_noise_std = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::EKF_SENSOR_NOISE:
            candidate.ekf_sensor_noise_std = floatFromBits(value);
            break;
        case RuntimeSettingsParameter::Key::INACTIVITY_TIMEOUT_MS:
            candidate.running_state_inactivity_timeout_ms = value;
            break;
        case RuntimeSettingsParameter::Key::AXIS_OUTPUT_LIMIT:
            candidate.axis_limit = static_cast<uint16_t>(value);
            break;
        default:
            return SetResult::UNKNOWN_KEY;
    }

    if (!RuntimeSettingsParameter::isValidGlowBrightness(candidate.led_input_glow_min_brightness, candidate.led_brightness, candidate.led_input_glow_max_brightness)) {
        return SetResult::INVALID_VALUE;
    }

    m_config = candidate;
    mark_dirty();
    if (save()) {
        m_save_error_logged = false;
        return SetResult::APPLIED;
    }
    return SetResult::APPLIED_NOT_SAVED;
}

bool RuntimeSettings::load()
{
    if (!FilesystemManager::isReady()) {
        return false;
    }

    File file = LittleFS.open(SETTINGS_PATH, "r");
    if (!file) {
        return false;
    }

    const size_t file_size = file.size();
    uint8_t data[SETTINGS_FILE_SIZE]{};
    const size_t bytes_read = file.read(data, file_size <= sizeof(data) ? file_size : sizeof(data));
    const bool exact_size = bytes_read == file_size;
    file.close();

    if (!exact_size || file_size != SETTINGS_FILE_SIZE) {
        return false;
    }

    RuntimeSettingsRecord::Values values{};
    if (RuntimeSettingsRecord::decode(data, file_size, values) != RuntimeSettingsRecord::DecodeResult::VALID) {
        return false;
    }

    m_config.led_brightness = values.led_brightness;
    m_config.input_glow_enabled = values.input_glow_enabled;
    m_config.led_master_enabled = values.led_master_enabled;
    m_config.led_status_dim_brightness = values.led_status_dim_brightness;
    m_config.led_running_color = values.led_running_color;
    m_config.led_running_without_calibration_color = values.led_running_without_calibration_color;
    m_config.led_input_glow_color = values.led_input_glow_color;
    m_config.led_input_glow_min_brightness = values.led_input_glow_min_brightness;
    m_config.led_input_glow_max_brightness = values.led_input_glow_max_brightness;
    m_config.normalization_x_max = values.normalization_x_max;
    m_config.normalization_x_min = values.normalization_x_min;
    m_config.normalization_y_max = values.normalization_y_max;
    m_config.normalization_y_min = values.normalization_y_min;
    m_config.normalization_z_max = values.normalization_z_max;
    m_config.normalization_z_min = values.normalization_z_min;
    m_config.normalization_rx_max = values.normalization_rx_max;
    m_config.normalization_rx_min = values.normalization_rx_min;
    m_config.normalization_ry_max = values.normalization_ry_max;
    m_config.normalization_ry_min = values.normalization_ry_min;
    m_config.normalization_rz_max = values.normalization_rz_max;
    m_config.normalization_rz_min = values.normalization_rz_min;
    m_config.deadzone_translation_threshold = values.deadzone_translation_threshold;
    m_config.deadzone_rotation_threshold = values.deadzone_rotation_threshold;
    m_config.isolation_power = values.isolation_power;
    m_config.ekf_process_noise_std = values.ekf_process_noise_std;
    m_config.ekf_sensor_noise_std = values.ekf_sensor_noise_std;
    m_config.running_state_inactivity_timeout_ms = values.inactivity_timeout_ms;
    m_config.axis_limit = values.axis_limit;
    return true;
}

bool RuntimeSettings::save()
{
    if (!FilesystemManager::isReady()) {
        return false;
    }

    uint8_t data[SETTINGS_FILE_SIZE]{};
    const RuntimeSettingsRecord::Values values{m_config.led_brightness, m_config.input_glow_enabled, m_config.led_master_enabled, m_config.led_status_dim_brightness, m_config.led_running_color, m_config.led_running_without_calibration_color, m_config.led_input_glow_color, m_config.led_input_glow_min_brightness, m_config.led_input_glow_max_brightness, m_config.normalization_x_max, m_config.normalization_x_min, m_config.normalization_y_max, m_config.normalization_y_min, m_config.normalization_z_max, m_config.normalization_z_min, m_config.normalization_rx_max, m_config.normalization_rx_min, m_config.normalization_ry_max, m_config.normalization_ry_min, m_config.normalization_rz_max, m_config.normalization_rz_min, m_config.deadzone_translation_threshold, m_config.deadzone_rotation_threshold, m_config.isolation_power, m_config.ekf_process_noise_std, m_config.ekf_sensor_noise_std, m_config.running_state_inactivity_timeout_ms, m_config.axis_limit};
    if (!RuntimeSettingsRecord::encode(values, data, sizeof(data))) {
        return false;
    }

    File file = LittleFS.open(SETTINGS_PATH, "w");
    if (!file) {
        return false;
    }

    const size_t bytes_written = file.write(data, sizeof(data));
    file.flush();
    file.close();
    if (bytes_written != sizeof(data)) {
        return false;
    }

    m_dirty = false;
    return true;
}

void RuntimeSettings::mark_dirty()
{
    m_dirty = true;
    m_last_change_time_ms = millis();
}
