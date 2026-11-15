#include "config.h"

#include "normalization.h"
#include "normalization_math.h"
#include "translation_normalization.h"

#include <math.h>

void Normalization::apply_normalization_deadzone_isolation(float state[12], float return_state[12], const RuntimeFilterConfig& config)
{
    const float rotation_limits_max[3] = {
      config.rotation_limits_max[0] * (3.14159265f / 180.0f),
      config.rotation_limits_max[1] * (3.14159265f / 180.0f),
      config.rotation_limits_max[2] * (3.14159265f / 180.0f),
    }; // radians
    const float rotation_limits_min[3] = {
      config.rotation_limits_min[0] * (3.14159265f / 180.0f),
      config.rotation_limits_min[1] * (3.14159265f / 180.0f),
      config.rotation_limits_min[2] * (3.14159265f / 180.0f),
    }; // radians

    // == Scale translation and rotation values relative to their configured limits.
    // Values may temporarily exceed [-1, 1]; the isolation step bounds the final pose.
    // Use the same scaling for velocities so deadzone and isolation gains remain coupled.
    // This makes
    // - x,y,z: mm -> effort%
    // - rx,ry,rz: radians -> effort%
    // - vx,vy,vz: mm/s -> effort%/s
    // - vrx,vry,vrz: radians/s -> effort%/s
    float normalized_state[12];
    for (int i = 0; i < 3; ++i) {
        normalized_state[i] = TranslationNormalization::scale(state[i], state[i], config.translation_limits_max[i], config.translation_limits_min[i]);
        normalized_state[i + 6] = TranslationNormalization::scale(state[i + 6], state[i], config.translation_limits_max[i], config.translation_limits_min[i]);
        normalized_state[i + 3] = NormalizationMath::scaleRotation(state[i + 3], config.rotation_limits_max[i], config.rotation_limits_min[i]);
        normalized_state[i + 9] = NormalizationMath::scaleRotation(state[i + 9], config.rotation_limits_max[i], config.rotation_limits_min[i]);
    }

    // == Deadzone
    // Treat translation and rotation separately, as they may have different deadzone thresholds.
    // Use magnitude of translation and rotation vectors to determine if they are within the deadzone.
    // Velocities are also zeroed out if the corresponding translation or rotation is within the deadzone, to prevent drift.
    const float translation_deadzone_threshold = config.translation_deadzone_threshold;
    const float rotation_deadzone_threshold = config.rotation_deadzone_threshold;

    NormalizationMath::apply3dDeadzoneCoupled(&normalized_state[0], &normalized_state[6], translation_deadzone_threshold, 1.0f);
    NormalizationMath::apply3dDeadzoneCoupled(&normalized_state[3], &normalized_state[9], rotation_deadzone_threshold, 1.0f);

    // == 6DoF Dominance Isolation
    // The idea is to apply power of X (2 or 3) to all 6 DoFs, and then normalize them back to [-1, 1] range.
    // This ensures that if one DoF is dominant, it will be preserved, while the others will be suppressed.
    float mag_6dof = 0.0f;
    for (int i = 0; i < 6; ++i) {
        mag_6dof += normalized_state[i] * normalized_state[i];
    }
    mag_6dof = sqrt(mag_6dof); // Magnitude of the 6DoF vector

    // Bail early if the magnitude is zero to avoid division by zero
    if (mag_6dof <= 1e-8f) {
        for (int i = 0; i < 12; ++i) {
            return_state[i] = 0.0f;
        }
        return;
    }

    // Handle power curve for isolation.
    // WARNING: Only values of 1, 2, 3, and 0.5 are optimized for RP2350 hardware. Other values will be slow.
    const float power = config.isolation_power;

    float clamped_mag_6dof = (mag_6dof > 1.0f) ? 1.0f : mag_6dof; // Clamp to [0, 1] range
    float curved_mag_6dof = NormalizationMath::applyPower(clamped_mag_6dof, power);

    float snapped_mag = 0.0f;
    float snapped_effort[6] = {0.0f};

    for (int i = 0; i < 6; ++i) {
        float dir = normalized_state[i] / mag_6dof; // Direction of the DoF
        float sign = (dir >= 0.0f) ? 1.0f : -1.0f;

        snapped_effort[i] = sign * NormalizationMath::applyPower(fabsf(dir), power);
        snapped_mag += snapped_effort[i] * snapped_effort[i];
    }
    snapped_mag = sqrtf(snapped_mag); // Magnitude of the snapped effort vector

    // Reconstruct the gain for each DoF
    for (int i = 0; i < 6; ++i) {
        float final_pos = (snapped_effort[i] / snapped_mag) * curved_mag_6dof; // Scale by the curved magnitude

        // Determin the gain to apply to the velocity as well, based on the position gain.
        float axis_gain = (fabsf(normalized_state[i]) > 1e-8f) ? (final_pos / normalized_state[i]) : 0.0f;
        return_state[i] = final_pos; // Update the position
        return_state[i + 6] = normalized_state[i + 6] * axis_gain;
    }
}