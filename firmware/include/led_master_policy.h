#pragma once

#include <stdint.h>

namespace LedMasterPolicy {
    inline bool suppressRunning(bool master_enabled, bool animation_running, bool is_running_color)
    {
        return !master_enabled && !animation_running && is_running_color;
    }

    inline uint8_t brightness(bool master_enabled, uint8_t normal_brightness, uint8_t status_brightness, bool is_running_color, bool animation_running)
    {
        if (master_enabled) {
            return normal_brightness;
        }
        return is_running_color && !animation_running ? 0 : status_brightness;
    }
}
