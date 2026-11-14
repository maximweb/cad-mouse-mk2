#pragma once

#include "config.h"

#include <Arduino.h>

class RuntimeSettings {
public:
    enum class SetResult {
        APPLIED,
        UNKNOWN_PARAMETER,
        INVALID_VALUE,
    };

    static constexpr uint8_t PARAMETER_LED_BRIGHTNESS = 0x01;
    static constexpr uint8_t PARAMETER_INPUT_GLOW_ENABLED = 0x02;

    static RuntimeSettings& instance();

    bool begin();
    void task();

    uint8_t ledBrightness() const;
    bool inputGlowEnabled() const;

    SetResult setParameter(uint8_t parameter_id, uint8_t value);

private:
    uint8_t m_led_brightness{LED_BRIGHTNESS};
    bool m_input_glow_enabled{LED_USE_INPUT_GLOW_EFFECT};
    bool m_dirty{false};
    uint32_t m_last_change_time_ms{0};
    bool m_save_error_logged{false};

    bool load();
    bool save();
    void mark_dirty();
};
