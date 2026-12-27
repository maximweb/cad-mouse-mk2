#pragma once

#include "config.h"
#include "runtime_settings_parameter.h"

#include <Arduino.h>

class RuntimeSettings {
public:
    struct RuntimeConfig {
        uint8_t led_brightness{LED_BRIGHTNESS};
        bool input_glow_enabled{LED_USE_INPUT_GLOW_EFFECT};
        bool led_master_enabled{LED_MASTER_ENABLED};
        uint8_t led_status_dim_brightness{LED_STATUS_DIM_BRIGHTNESS};
        uint32_t led_running_color{LED_RUNNING_COLOR};
        uint32_t led_running_without_calibration_color{LED_RUNNING_WITHOUT_CALIBRATION_COLOR};
        uint32_t led_input_glow_color{LED_INPUT_GLOW_COLOR};
        bool input_glow_use_axis_colors{LED_INPUT_GLOW_USE_AXIS_COLORS};
        uint32_t led_input_glow_axis_colors[12]{
          LED_INPUT_GLOW_X_POS_COLOR, LED_INPUT_GLOW_X_NEG_COLOR,
          LED_INPUT_GLOW_Y_POS_COLOR, LED_INPUT_GLOW_Y_NEG_COLOR,
          LED_INPUT_GLOW_Z_POS_COLOR, LED_INPUT_GLOW_Z_NEG_COLOR,
          LED_INPUT_GLOW_RX_POS_COLOR, LED_INPUT_GLOW_RX_NEG_COLOR,
          LED_INPUT_GLOW_RY_POS_COLOR, LED_INPUT_GLOW_RY_NEG_COLOR,
          LED_INPUT_GLOW_RZ_POS_COLOR, LED_INPUT_GLOW_RZ_NEG_COLOR,
        };
        uint8_t led_input_glow_min_brightness{LED_INPUT_GLOW_MIN_BRIGHTNESS};
        uint8_t led_input_glow_max_brightness{LED_INPUT_GLOW_MAX_BRIGHTNESS};
        float normalization_x_max{NORMALIZATION_X_MAX};
        float normalization_x_min{NORMALIZATION_X_MIN};
        float normalization_y_max{NORMALIZATION_Y_MAX};
        float normalization_y_min{NORMALIZATION_Y_MIN};
        float normalization_z_max{NORMALIZATION_Z_MAX};
        float normalization_z_min{NORMALIZATION_Z_MIN};
        float normalization_rx_max{NORMALIZATION_RX_MAX};
        float normalization_rx_min{NORMALIZATION_RX_MIN};
        float normalization_ry_max{NORMALIZATION_RY_MAX};
        float normalization_ry_min{NORMALIZATION_RY_MIN};
        float normalization_rz_max{NORMALIZATION_RZ_MAX};
        float normalization_rz_min{NORMALIZATION_RZ_MIN};
        float deadzone_translation_threshold{DEADZONE_TRANSLATION_THRESHOLD};
        float deadzone_rotation_threshold{DEADZONE_ROTATION_THRESHOLD};
        float isolation_power{ISOLATION_POWER};
        float response_curve_power{RESPONSE_CURVE_POWER};
        float ekf_process_noise_std{EKF_PROCESS_NOISE_STD};
        float ekf_sensor_noise_std{EKF_SENSOR_NOISE_STD};
        uint32_t running_state_inactivity_timeout_ms{RUNNING_STATE_INACTIVITY_TIMEOUT_MS};
        uint16_t axis_limit{AXIS_LIMIT};
    };

    enum class SetResult {
        APPLIED,
        APPLIED_NOT_SAVED,
        UNKNOWN_KEY,
        INVALID_VALUE,
    };

    static RuntimeSettings& instance();

    bool begin();
    void task();

    RuntimeConfig snapshot() const;
    /**
     * @brief The settings the motion filter runs with: tried values while a trial is active,
     *        otherwise the saved ones.
     */
    RuntimeConfig active() const;
    /**
     * @brief Run the motion filter with a value that is kept in memory only.
     *
     * Saved settings are untouched. Any persisting change or a reboot ends the trial. Core 0 only.
     *
     * @param key A normalization limit, deadzone or power; other keys give UNKNOWN_KEY.
     * @param value Raw value as for setParameter().
     * @return APPLIED, UNKNOWN_KEY or INVALID_VALUE.
     */
    SetResult tryParameter(RuntimeSettingsParameter::Key key, uint32_t value);
    bool resetToDefaults();
    bool saveSnapshot(const RuntimeConfig& config);
    uint8_t ledBrightness() const;
    bool inputGlowEnabled() const;
    bool ledMasterEnabled() const;
    uint8_t ledStatusDimBrightness() const;
    uint32_t ledRunningColor() const;
    uint32_t ledRunningWithoutCalibrationColor() const;
    uint32_t ledInputGlowColor() const;
    /** @brief Whether Glow uses the signed-axis palette instead of one color. */
    bool inputGlowUsesAxisColors() const;
    /**
     * @brief Copy the signed-axis Glow colors in X+, X-, Y+, Y-, Z+, Z-,
     *        RX+, RX-, RY+, RY-, RZ+, RZ- order.
     * @param colors Receives the 12 RGB24 colors.
     */
    void ledInputGlowAxisColors(uint32_t (&colors)[12]) const;
    uint8_t ledInputGlowMinBrightness() const;
    uint8_t ledInputGlowMaxBrightness() const;

    bool getParameter(RuntimeSettingsParameter::Key key, uint32_t& value) const;
    SetResult setParameter(RuntimeSettingsParameter::Key key, uint32_t value);

private:
    RuntimeConfig m_config{};
    RuntimeConfig m_trial{};
    bool m_trial_active{false};
    bool m_dirty{false};
    uint32_t m_last_change_time_ms{0};
    bool m_save_error_logged{false};

    bool load();
    bool save();
    void mark_dirty();
    static SetResult applyValue(RuntimeSettingsParameter::Key key, uint32_t value, RuntimeConfig& candidate);
};
