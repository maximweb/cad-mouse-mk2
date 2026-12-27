#pragma once

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "runtime_settings_parameter.h"

namespace RuntimeSettingsRecord {
    constexpr uint8_t MAGIC[3] = {'C', 'M', 'S'};
    constexpr uint8_t VERSION = 2;
    constexpr uint8_t PAYLOAD_SIZE = 130;
    constexpr size_t FILE_SIZE = 136;

    static_assert(sizeof(float) == sizeof(uint32_t), "Runtime settings require 32-bit floats");

    enum class DecodeResult {
        VALID,
        INVALID_SIZE,
        INVALID_MAGIC,
        UNSUPPORTED_VERSION,
        INVALID_PAYLOAD_SIZE,
        INVALID_VALUE,
        INVALID_CHECKSUM,
    };

    struct Values {
        uint8_t led_brightness;
        bool input_glow_enabled;
        bool led_master_enabled;
        uint8_t led_status_dim_brightness;
        uint32_t led_running_color;
        uint32_t led_running_without_calibration_color;
        uint32_t led_input_glow_color;
        uint8_t led_input_glow_min_brightness;
        uint8_t led_input_glow_max_brightness;
        float normalization_x_max;
        float normalization_x_min;
        float normalization_y_max;
        float normalization_y_min;
        float normalization_z_max;
        float normalization_z_min;
        float normalization_rx_max;
        float normalization_rx_min;
        float normalization_ry_max;
        float normalization_ry_min;
        float normalization_rz_max;
        float normalization_rz_min;
        float deadzone_translation_threshold;
        float deadzone_rotation_threshold;
        float isolation_power;
        float response_curve_power;
        float ekf_process_noise_std;
        float ekf_sensor_noise_std;
        uint32_t inactivity_timeout_ms;
        uint16_t axis_limit;
        bool input_glow_use_axis_colors;
        uint32_t led_input_glow_axis_colors[12];
    };

    inline bool isValidMotionSettings(const Values& values)
    {
        return RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::TRANSLATION_X_MAX, values.normalization_x_max) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::TRANSLATION_X_MIN, values.normalization_x_min) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::TRANSLATION_Y_MAX, values.normalization_y_max) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::TRANSLATION_Y_MIN, values.normalization_y_min) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::TRANSLATION_Z_MAX, values.normalization_z_max) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::TRANSLATION_Z_MIN, values.normalization_z_min) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::ROTATION_X_MAX, values.normalization_rx_max) &&
               RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::ROTATION_X_MIN, values.normalization_rx_min) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::ROTATION_Y_MAX, values.normalization_ry_max) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::ROTATION_Y_MIN, values.normalization_ry_min) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::ROTATION_Z_MAX, values.normalization_rz_max) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::ROTATION_Z_MIN, values.normalization_rz_min) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::TRANSLATION_DEADZONE, values.deadzone_translation_threshold) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::ROTATION_DEADZONE, values.deadzone_rotation_threshold) &&
               RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::ISOLATION_CURVE_POWER, values.isolation_power) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::RESPONSE_CURVE, values.response_curve_power) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::EKF_PROCESS_NOISE, values.ekf_process_noise_std) && RuntimeSettingsParameter::isValidFloatParameter(RuntimeSettingsParameter::Key::EKF_SENSOR_NOISE, values.ekf_sensor_noise_std);
    }

    inline float decodeFloat32(const uint8_t* data)
    {
        const uint32_t bits = static_cast<uint32_t>(data[0]) | (static_cast<uint32_t>(data[1]) << 8) | (static_cast<uint32_t>(data[2]) << 16) | (static_cast<uint32_t>(data[3]) << 24);
        float value;
        memcpy(&value, &bits, sizeof(value));
        return value;
    }

    inline void encodeFloat32(float value, uint8_t* data)
    {
        uint32_t bits;
        memcpy(&bits, &value, sizeof(bits));
        data[0] = static_cast<uint8_t>(bits);
        data[1] = static_cast<uint8_t>(bits >> 8);
        data[2] = static_cast<uint8_t>(bits >> 16);
        data[3] = static_cast<uint8_t>(bits >> 24);
    }

    inline uint32_t decodeUint32(const uint8_t* data)
    {
        return static_cast<uint32_t>(data[0]) | (static_cast<uint32_t>(data[1]) << 8) | (static_cast<uint32_t>(data[2]) << 16) | (static_cast<uint32_t>(data[3]) << 24);
    }

    inline void encodeUint32(uint32_t value, uint8_t* data)
    {
        data[0] = static_cast<uint8_t>(value);
        data[1] = static_cast<uint8_t>(value >> 8);
        data[2] = static_cast<uint8_t>(value >> 16);
        data[3] = static_cast<uint8_t>(value >> 24);
    }

    inline uint16_t decodeUint16(const uint8_t* data)
    {
        return static_cast<uint16_t>(data[0] | (static_cast<uint16_t>(data[1]) << 8));
    }

    inline void encodeUint16(uint16_t value, uint8_t* data)
    {
        data[0] = static_cast<uint8_t>(value);
        data[1] = static_cast<uint8_t>(value >> 8);
    }

    inline uint8_t checksum(const uint8_t* data, size_t length)
    {
        uint8_t value = 0xA7;
        for (size_t i = 0; i < length; ++i) {
            value ^= data[i];
            for (uint8_t bit = 0; bit < 8; ++bit) {
                value = (value & 0x80) ? static_cast<uint8_t>((value << 1) ^ 0x07) : static_cast<uint8_t>(value << 1);
            }
        }
        return value;
    }

    inline DecodeResult decode(const uint8_t* data, size_t length, Values& values)
    {
        if (data == nullptr || length != FILE_SIZE) {
            return DecodeResult::INVALID_SIZE;
        }
        if (data[0] != MAGIC[0] || data[1] != MAGIC[1] || data[2] != MAGIC[2]) {
            return DecodeResult::INVALID_MAGIC;
        }
        if (data[3] != VERSION) {
            return DecodeResult::UNSUPPORTED_VERSION;
        }
        if (data[4] != PAYLOAD_SIZE) {
            return DecodeResult::INVALID_PAYLOAD_SIZE;
        }
        if (data[6] > 1 || data[7] > 1 || data[18] > data[5] || data[5] > data[19] || data[94] > 1) {
            return DecodeResult::INVALID_VALUE;
        }
        if (checksum(data, FILE_SIZE - 1) != data[FILE_SIZE - 1]) {
            return DecodeResult::INVALID_CHECKSUM;
        }

        const Values decoded{
          data[5], data[6] != 0, data[7] != 0, data[8], static_cast<uint32_t>(data[9] << 16 | data[10] << 8 | data[11]), static_cast<uint32_t>(data[12] << 16 | data[13] << 8 | data[14]), static_cast<uint32_t>(data[15] << 16 | data[16] << 8 | data[17]), data[18], data[19], decodeFloat32(&data[20]), decodeFloat32(&data[24]), decodeFloat32(&data[28]), decodeFloat32(&data[32]), decodeFloat32(&data[36]), decodeFloat32(&data[40]), decodeFloat32(&data[44]), decodeFloat32(&data[48]), decodeFloat32(&data[52]), decodeFloat32(&data[56]), decodeFloat32(&data[60]), decodeFloat32(&data[64]), decodeFloat32(&data[68]), decodeFloat32(&data[72]), decodeFloat32(&data[76]), decodeFloat32(&data[131]), decodeFloat32(&data[80]), decodeFloat32(&data[84]), decodeUint32(&data[88]), decodeUint16(&data[92]), data[94] != 0,
          {
            static_cast<uint32_t>(data[95] << 16 | data[96] << 8 | data[97]),
            static_cast<uint32_t>(data[98] << 16 | data[99] << 8 | data[100]),
            static_cast<uint32_t>(data[101] << 16 | data[102] << 8 | data[103]),
            static_cast<uint32_t>(data[104] << 16 | data[105] << 8 | data[106]),
            static_cast<uint32_t>(data[107] << 16 | data[108] << 8 | data[109]),
            static_cast<uint32_t>(data[110] << 16 | data[111] << 8 | data[112]),
            static_cast<uint32_t>(data[113] << 16 | data[114] << 8 | data[115]),
            static_cast<uint32_t>(data[116] << 16 | data[117] << 8 | data[118]),
            static_cast<uint32_t>(data[119] << 16 | data[120] << 8 | data[121]),
            static_cast<uint32_t>(data[122] << 16 | data[123] << 8 | data[124]),
            static_cast<uint32_t>(data[125] << 16 | data[126] << 8 | data[127]),
            static_cast<uint32_t>(data[128] << 16 | data[129] << 8 | data[130]),
          },
        };
        if (!isValidMotionSettings(decoded) || !RuntimeSettingsParameter::isValidUint32Parameter(RuntimeSettingsParameter::Key::INACTIVITY_TIMEOUT_MS, decoded.inactivity_timeout_ms) || !RuntimeSettingsParameter::isValidUint16Parameter(RuntimeSettingsParameter::Key::AXIS_OUTPUT_LIMIT, decoded.axis_limit)) {
            return DecodeResult::INVALID_VALUE;
        }
        values = decoded;
        return DecodeResult::VALID;
    }

    inline bool encode(const Values& values, uint8_t* data, size_t capacity)
    {
        if (data == nullptr || capacity < FILE_SIZE || values.led_running_color > 0xFFFFFF || values.led_running_without_calibration_color > 0xFFFFFF || values.led_input_glow_color > 0xFFFFFF || values.led_input_glow_min_brightness > values.led_brightness || values.led_brightness > values.led_input_glow_max_brightness || !isValidMotionSettings(values) || !RuntimeSettingsParameter::isValidUint32Parameter(RuntimeSettingsParameter::Key::INACTIVITY_TIMEOUT_MS, values.inactivity_timeout_ms) || !RuntimeSettingsParameter::isValidUint16Parameter(RuntimeSettingsParameter::Key::AXIS_OUTPUT_LIMIT, values.axis_limit)) {
            return false;
        }
        for (uint8_t i = 0; i < 12; ++i) {
            if (values.led_input_glow_axis_colors[i] > 0xFFFFFF) {
                return false;
            }
        }

        data[0] = MAGIC[0];
        data[1] = MAGIC[1];
        data[2] = MAGIC[2];
        data[3] = VERSION;
        data[4] = PAYLOAD_SIZE;
        data[5] = values.led_brightness;
        data[6] = values.input_glow_enabled ? 1 : 0;
        data[7] = values.led_master_enabled ? 1 : 0;
        data[8] = values.led_status_dim_brightness;
        data[9] = static_cast<uint8_t>(values.led_running_color >> 16);
        data[10] = static_cast<uint8_t>(values.led_running_color >> 8);
        data[11] = static_cast<uint8_t>(values.led_running_color);
        data[12] = static_cast<uint8_t>(values.led_running_without_calibration_color >> 16);
        data[13] = static_cast<uint8_t>(values.led_running_without_calibration_color >> 8);
        data[14] = static_cast<uint8_t>(values.led_running_without_calibration_color);
        data[15] = static_cast<uint8_t>(values.led_input_glow_color >> 16);
        data[16] = static_cast<uint8_t>(values.led_input_glow_color >> 8);
        data[17] = static_cast<uint8_t>(values.led_input_glow_color);
        data[18] = values.led_input_glow_min_brightness;
        data[19] = values.led_input_glow_max_brightness;
        encodeFloat32(values.normalization_x_max, &data[20]);
        encodeFloat32(values.normalization_x_min, &data[24]);
        encodeFloat32(values.normalization_y_max, &data[28]);
        encodeFloat32(values.normalization_y_min, &data[32]);
        encodeFloat32(values.normalization_z_max, &data[36]);
        encodeFloat32(values.normalization_z_min, &data[40]);
        encodeFloat32(values.normalization_rx_max, &data[44]);
        encodeFloat32(values.normalization_rx_min, &data[48]);
        encodeFloat32(values.normalization_ry_max, &data[52]);
        encodeFloat32(values.normalization_ry_min, &data[56]);
        encodeFloat32(values.normalization_rz_max, &data[60]);
        encodeFloat32(values.normalization_rz_min, &data[64]);
        encodeFloat32(values.deadzone_translation_threshold, &data[68]);
        encodeFloat32(values.deadzone_rotation_threshold, &data[72]);
        encodeFloat32(values.isolation_power, &data[76]);
        encodeFloat32(values.ekf_process_noise_std, &data[80]);
        encodeFloat32(values.ekf_sensor_noise_std, &data[84]);
        encodeUint32(values.inactivity_timeout_ms, &data[88]);
        encodeUint16(values.axis_limit, &data[92]);
        data[94] = values.input_glow_use_axis_colors ? 1 : 0;
        for (uint8_t i = 0; i < 12; ++i) {
            const uint32_t color = values.led_input_glow_axis_colors[i];
            const size_t offset = 95 + static_cast<size_t>(i) * 3;
            data[offset] = static_cast<uint8_t>(color >> 16);
            data[offset + 1] = static_cast<uint8_t>(color >> 8);
            data[offset + 2] = static_cast<uint8_t>(color);
        }
        encodeFloat32(values.response_curve_power, &data[131]);
        data[FILE_SIZE - 1] = checksum(data, FILE_SIZE - 1);
        return true;
    }
}