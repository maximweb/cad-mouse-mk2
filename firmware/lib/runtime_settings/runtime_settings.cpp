#include "runtime_settings.h"

#include "filesystem_manager.h"
#include "runtime_settings_record.h"
#include <LittleFS.h>

namespace {
    constexpr char SETTINGS_PATH[] = "/runtime_settings.bin";
    constexpr char SETTINGS_TEMP_PATH[] = "/runtime_settings.tmp";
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

    bool recover_temporary_settings()
    {
        if (!LittleFS.exists(SETTINGS_TEMP_PATH)) {
            return false;
        }

        File file = LittleFS.open(SETTINGS_TEMP_PATH, "r");
        if (!file) {
            return false;
        }
        uint8_t data[SETTINGS_FILE_SIZE]{};
        const size_t size = file.size();
        const size_t bytes_read = size <= sizeof(data) ? file.read(data, size) : 0;
        file.close();
        if (size != SETTINGS_FILE_SIZE || bytes_read != size) {
            return false;
        }

        RuntimeSettingsRecord::Values values{};
        if (RuntimeSettingsRecord::decode(data, size, values) != RuntimeSettingsRecord::DecodeResult::VALID) {
            return false;
        }
        if (LittleFS.exists(SETTINGS_PATH) && !LittleFS.remove(SETTINGS_PATH)) {
            return false;
        }
        return LittleFS.rename(SETTINGS_TEMP_PATH, SETTINGS_PATH);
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

    if (!LittleFS.exists(SETTINGS_PATH) && LittleFS.exists(SETTINGS_TEMP_PATH)) {
        if (!recover_temporary_settings()) {
            Serial.println("Runtime settings recovery file is invalid; preserving it and keeping config.h defaults.");
            return false;
        }
    }

    if (!LittleFS.exists(SETTINGS_PATH)) {
        m_dirty = true;
        return save();
    }

    if (!load() && !(LittleFS.exists(SETTINGS_TEMP_PATH) && recover_temporary_settings() && load())) {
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

RuntimeSettings::RuntimeConfig RuntimeSettings::active() const
{
    return m_trial_active ? m_trial : m_config;
}

RuntimeSettings::SetResult RuntimeSettings::tryParameter(RuntimeSettingsParameter::Key key, uint32_t value)
{
    if (key < RuntimeSettingsParameter::Key::TRANSLATION_X_MAX || key > RuntimeSettingsParameter::Key::RESPONSE_CURVE) {
        return SetResult::UNKNOWN_KEY;
    }
    RuntimeConfig candidate = active();
    const SetResult result = applyValue(key, value, candidate);
    if (result == SetResult::APPLIED) {
        m_trial = candidate;
        m_trial_active = true;
    }
    return result;
}

bool RuntimeSettings::resetToDefaults()
{
    return saveSnapshot(RuntimeConfig{});
}

bool RuntimeSettings::saveSnapshot(const RuntimeConfig& config)
{
    m_config = config;
    m_trial_active = false;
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

bool RuntimeSettings::inputGlowUsesAxisColors() const
{
    return m_config.input_glow_use_axis_colors;
}

void RuntimeSettings::ledInputGlowAxisColors(uint32_t (&colors)[12]) const
{
    for (uint8_t i = 0; i < 12; ++i) {
        colors[i] = m_config.led_input_glow_axis_colors[i];
    }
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
    uint8_t axis_color_index = 0;
    if (RuntimeSettingsParameter::inputGlowAxisColorIndex(key, axis_color_index)) {
        value = m_config.led_input_glow_axis_colors[axis_color_index];
        return true;
    }

    switch (key) {
        case RuntimeSettingsParameter::Key::BRIGHTNESS:
            value = m_config.led_brightness;
            return true;
        case RuntimeSettingsParameter::Key::INPUT_GLOW_EFFECT:
            value = m_config.input_glow_enabled ? 1 : 0;
            return true;
        case RuntimeSettingsParameter::Key::INPUT_GLOW_USE_AXIS_COLORS:
            value = m_config.input_glow_use_axis_colors ? 1 : 0;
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
        case RuntimeSettingsParameter::Key::RESPONSE_CURVE:
            value = floatToBits(m_config.response_curve_power);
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

RuntimeSettings::SetResult RuntimeSettings::applyValue(RuntimeSettingsParameter::Key key, uint32_t value, RuntimeConfig& candidate)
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

    switch (key) {
        case RuntimeSettingsParameter::Key::BRIGHTNESS:
            candidate.led_brightness = static_cast<uint8_t>(value);
            break;
        case RuntimeSettingsParameter::Key::INPUT_GLOW_EFFECT:
            candidate.input_glow_enabled = value != 0;
            break;
        case RuntimeSettingsParameter::Key::INPUT_GLOW_USE_AXIS_COLORS:
            candidate.input_glow_use_axis_colors = value != 0;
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
        case RuntimeSettingsParameter::Key::RESPONSE_CURVE:
            candidate.response_curve_power = floatFromBits(value);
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
        default: {
            uint8_t axis_color_index = 0;
            if (!RuntimeSettingsParameter::inputGlowAxisColorIndex(key, axis_color_index)) {
                return SetResult::UNKNOWN_KEY;
            }
            candidate.led_input_glow_axis_colors[axis_color_index] = value;
            break;
        }
    }

    if (!RuntimeSettingsParameter::isValidGlowBrightness(candidate.led_input_glow_min_brightness, candidate.led_brightness, candidate.led_input_glow_max_brightness)) {
        return SetResult::INVALID_VALUE;
    }
    return SetResult::APPLIED;
}

RuntimeSettings::SetResult RuntimeSettings::setParameter(RuntimeSettingsParameter::Key key, uint32_t value)
{
    RuntimeConfig candidate = m_config;
    const SetResult result = applyValue(key, value, candidate);
    if (result != SetResult::APPLIED) {
        return result;
    }

    m_config = candidate;
    m_trial_active = false;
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
    const RuntimeSettingsRecord::DecodeResult decode_result = RuntimeSettingsRecord::decode(data, file_size, values);
    if (decode_result != RuntimeSettingsRecord::DecodeResult::VALID) {
        return false;
    }

    m_config.led_brightness = values.led_brightness;
    m_config.input_glow_enabled = values.input_glow_enabled;
    m_config.led_master_enabled = values.led_master_enabled;
    m_config.led_status_dim_brightness = values.led_status_dim_brightness;
    m_config.led_running_color = values.led_running_color;
    m_config.led_running_without_calibration_color = values.led_running_without_calibration_color;
    m_config.led_input_glow_color = values.led_input_glow_color;
    m_config.input_glow_use_axis_colors = values.input_glow_use_axis_colors;
    for (uint8_t i = 0; i < 12; ++i) {
        m_config.led_input_glow_axis_colors[i] = values.led_input_glow_axis_colors[i];
    }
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
    m_config.response_curve_power = values.response_curve_power;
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
    const RuntimeSettingsRecord::Values values{
      m_config.led_brightness, m_config.input_glow_enabled, m_config.led_master_enabled, m_config.led_status_dim_brightness, m_config.led_running_color, m_config.led_running_without_calibration_color, m_config.led_input_glow_color, m_config.led_input_glow_min_brightness, m_config.led_input_glow_max_brightness, m_config.normalization_x_max, m_config.normalization_x_min, m_config.normalization_y_max, m_config.normalization_y_min, m_config.normalization_z_max, m_config.normalization_z_min, m_config.normalization_rx_max, m_config.normalization_rx_min, m_config.normalization_ry_max, m_config.normalization_ry_min, m_config.normalization_rz_max, m_config.normalization_rz_min, m_config.deadzone_translation_threshold, m_config.deadzone_rotation_threshold, m_config.isolation_power, m_config.response_curve_power, m_config.ekf_process_noise_std, m_config.ekf_sensor_noise_std, m_config.running_state_inactivity_timeout_ms, m_config.axis_limit,
      m_config.input_glow_use_axis_colors,
      {
        m_config.led_input_glow_axis_colors[0], m_config.led_input_glow_axis_colors[1],
        m_config.led_input_glow_axis_colors[2], m_config.led_input_glow_axis_colors[3],
        m_config.led_input_glow_axis_colors[4], m_config.led_input_glow_axis_colors[5],
        m_config.led_input_glow_axis_colors[6], m_config.led_input_glow_axis_colors[7],
        m_config.led_input_glow_axis_colors[8], m_config.led_input_glow_axis_colors[9],
        m_config.led_input_glow_axis_colors[10], m_config.led_input_glow_axis_colors[11],
      },
    };
    if (!RuntimeSettingsRecord::encode(values, data, sizeof(data))) {
        return false;
    }

    if (LittleFS.exists(SETTINGS_TEMP_PATH) && !LittleFS.remove(SETTINGS_TEMP_PATH)) {
        return false;
    }

    File file = LittleFS.open(SETTINGS_TEMP_PATH, "w");
    if (!file) {
        return false;
    }

    const size_t bytes_written = file.write(data, sizeof(data));
    file.flush();
    file.close();
    if (bytes_written != sizeof(data)) {
        LittleFS.remove(SETTINGS_TEMP_PATH);
        return false;
    }

    File verify_file = LittleFS.open(SETTINGS_TEMP_PATH, "r");
    if (!verify_file) {
        return false;
    }
    uint8_t verify_data[SETTINGS_FILE_SIZE]{};
    const size_t verify_size = verify_file.size();
    const size_t verify_bytes = verify_size == sizeof(verify_data) ? verify_file.read(verify_data, verify_size) : 0;
    verify_file.close();
    RuntimeSettingsRecord::Values verify_values{};
    if (verify_bytes != sizeof(verify_data) || RuntimeSettingsRecord::decode(verify_data, sizeof(verify_data), verify_values) != RuntimeSettingsRecord::DecodeResult::VALID) {
        LittleFS.remove(SETTINGS_TEMP_PATH);
        return false;
    }

    if (LittleFS.exists(SETTINGS_PATH) && !LittleFS.remove(SETTINGS_PATH)) {
        return false;
    }
    if (!LittleFS.rename(SETTINGS_TEMP_PATH, SETTINGS_PATH)) {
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
