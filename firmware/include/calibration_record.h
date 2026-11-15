#pragma once

#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

namespace CalibrationRecord {
    constexpr uint8_t MAGIC[3] = {'C', 'A', 'L'};
    constexpr uint8_t VERSION = 1;
    constexpr uint8_t PAYLOAD_SIZE = 36;
    constexpr size_t FILE_SIZE = 42;

    enum class DecodeResult : uint8_t {
        VALID,
        INVALID_SIZE,
        INVALID_MAGIC,
        UNSUPPORTED_VERSION,
        INVALID_PAYLOAD_SIZE,
        INVALID_VALUE,
        INVALID_CHECKSUM,
    };

    struct Values {
        float magnetic_moments[3];
        float offsets[6];
    };

    inline uint8_t checksum(const uint8_t* data, size_t length)
    {
        uint8_t value = 0xA7;
        for (size_t index = 0; index < length; ++index) {
            value ^= data[index];
            for (uint8_t bit = 0; bit < 8; ++bit) {
                value = (value & 0x80) ? static_cast<uint8_t>((value << 1) ^ 0x07) : static_cast<uint8_t>(value << 1);
            }
        }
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

    inline float decodeFloat32(const uint8_t* data)
    {
        const uint32_t bits = static_cast<uint32_t>(data[0]) | (static_cast<uint32_t>(data[1]) << 8) | (static_cast<uint32_t>(data[2]) << 16) | (static_cast<uint32_t>(data[3]) << 24);
        float value;
        memcpy(&value, &bits, sizeof(value));
        return value;
    }

    inline bool isValid(const Values& values)
    {
        for (float value : values.magnetic_moments) {
            if (!isfinite(value)) {
                return false;
            }
        }
        for (float value : values.offsets) {
            if (!isfinite(value)) {
                return false;
            }
        }
        return true;
    }

    inline bool encode(const Values& values, uint8_t* data, size_t capacity)
    {
        if (data == nullptr || capacity < FILE_SIZE || !isValid(values)) {
            return false;
        }

        data[0] = MAGIC[0];
        data[1] = MAGIC[1];
        data[2] = MAGIC[2];
        data[3] = VERSION;
        data[4] = PAYLOAD_SIZE;
        for (uint8_t index = 0; index < 3; ++index) {
            encodeFloat32(values.magnetic_moments[index], &data[5 + index * 4]);
        }
        for (uint8_t index = 0; index < 6; ++index) {
            encodeFloat32(values.offsets[index], &data[17 + index * 4]);
        }
        data[FILE_SIZE - 1] = checksum(data, FILE_SIZE - 1);
        return true;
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
        if (checksum(data, FILE_SIZE - 1) != data[FILE_SIZE - 1]) {
            return DecodeResult::INVALID_CHECKSUM;
        }

        Values decoded{};
        for (uint8_t index = 0; index < 3; ++index) {
            decoded.magnetic_moments[index] = decodeFloat32(&data[5 + index * 4]);
        }
        for (uint8_t index = 0; index < 6; ++index) {
            decoded.offsets[index] = decodeFloat32(&data[17 + index * 4]);
        }
        if (!isValid(decoded)) {
            return DecodeResult::INVALID_VALUE;
        }
        values = decoded;
        return DecodeResult::VALID;
    }
}