#pragma once

#include <math.h>

namespace NormalizationMath {
    inline float scaleRotation(float value, float positive_limit_degrees, float negative_limit_degrees)
    {
        const float limit_degrees = value < 0.0f ? negative_limit_degrees : positive_limit_degrees;
        return value / (limit_degrees * (3.14159265f / 180.0f));
    }

    inline void apply3dDeadzoneCoupled(float* position, float* velocity, float deadzone_threshold, float max_value)
    {
        const float magnitude = sqrtf(position[0] * position[0] + position[1] * position[1] + position[2] * position[2]);
        if (magnitude <= 1e-8f || magnitude < deadzone_threshold) {
            for (int index = 0; index < 3; ++index) {
                position[index] = 0.0f;
                velocity[index] = 0.0f;
            }
            return;
        }

        const float scale = (magnitude - deadzone_threshold) / (max_value - deadzone_threshold) / magnitude;
        for (int index = 0; index < 3; ++index) {
            position[index] *= scale;
            velocity[index] *= scale;
        }
    }

    inline float applyPower(float value, float power)
    {
        if (value <= 1e-8f) {
            return 0.0f;
        }
        if (power == 1.0f) {
            return value;
        }
        if (power == 2.0f) {
            return value * value;
        }
        if (power == 3.0f) {
            return value * value * value;
        }
        if (power == 0.5f) {
            return sqrtf(value);
        }
        return powf(value, power);
    }
}