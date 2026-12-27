#pragma once

struct RuntimeFilterConfig {
    float translation_limits_max[3];
    float translation_limits_min[3];
    float rotation_limits_max[3];
    float rotation_limits_min[3];
    float translation_deadzone_threshold;
    float rotation_deadzone_threshold;
    float isolation_power;
    float response_curve_power;
    float ekf_process_noise_std;
    float ekf_sensor_noise_std;
};