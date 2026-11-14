#pragma once

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "runtime_settings_parameter.h"

namespace RuntimeSettingsRecord {
    constexpr uint8_t MAGIC[3] = {'C', 'M', 'S'};
    constexpr uint8_t VERSION = 5;
    constexpr uint8_t PAYLOAD_SIZE = 39;
    constexpr size_t FILE_SIZE = 45;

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
    };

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
        if (data[6] > 1 || data[7] > 1 || data[18] > data[5] || data[5] > data[19]) {
            return DecodeResult::INVALID_VALUE;
        }
        if (checksum(data, FILE_SIZE - 1) != data[FILE_SIZE - 1]) {
            return DecodeResult::INVALID_CHECKSUM;
        }

        const Values decoded{
          data[5],
          data[6] != 0,
          data[7] != 0,
          data[8],
          static_cast<uint32_t>(data[9] << 16 | data[10] << 8 | data[11]),
          static_cast<uint32_t>(data[12] << 16 | data[13] << 8 | data[14]),
          static_cast<uint32_t>(data[15] << 16 | data[16] << 8 | data[17]),
          data[18],
          data[19],
          decodeFloat32(&data[20]),
          decodeFloat32(&data[24]),
          decodeFloat32(&data[28]),
          decodeFloat32(&data[32]),
          decodeFloat32(&data[36]),
          decodeFloat32(&data[40]),
        };
        if (!RuntimeSettingsParameter::isValidTranslationNormalization(decoded.normalization_x_max) || !RuntimeSettingsParameter::isValidTranslationNormalization(decoded.normalization_x_min) || !RuntimeSettingsParameter::isValidTranslationNormalization(decoded.normalization_y_max) || !RuntimeSettingsParameter::isValidTranslationNormalization(decoded.normalization_y_min) || !RuntimeSettingsParameter::isValidTranslationNormalization(decoded.normalization_z_max) || !RuntimeSettingsParameter::isValidTranslationNormalization(decoded.normalization_z_min)) {
            return DecodeResult::INVALID_VALUE;
        }
        values = decoded;
        return DecodeResult::VALID;
    }

    inline bool encode(const Values& values, uint8_t* data, size_t capacity)
    {
        if (data == nullptr || capacity < FILE_SIZE || values.led_running_color > 0xFFFFFF || values.led_running_without_calibration_color > 0xFFFFFF || values.led_input_glow_color > 0xFFFFFF || values.led_input_glow_min_brightness > values.led_brightness || values.led_brightness > values.led_input_glow_max_brightness || !RuntimeSettingsParameter::isValidTranslationNormalization(values.normalization_x_max) || !RuntimeSettingsParameter::isValidTranslationNormalization(values.normalization_x_min) || !RuntimeSettingsParameter::isValidTranslationNormalization(values.normalization_y_max) || !RuntimeSettingsParameter::isValidTranslationNormalization(values.normalization_y_min) || !RuntimeSettingsParameter::isValidTranslationNormalization(values.normalization_z_max) || !RuntimeSettingsParameter::isValidTranslationNormalization(values.normalization_z_min)) {
            return false;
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
        data[44] = checksum(data, FILE_SIZE - 1);
        return true;
    }
}