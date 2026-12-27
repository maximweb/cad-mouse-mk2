#pragma once

#include <stddef.h>
#include <stdint.h>
#include <string.h>

namespace RuntimeSettingsParameter {
    enum class Key : uint8_t {
        BRIGHTNESS,
        INPUT_GLOW_EFFECT,
        INPUT_GLOW_USE_AXIS_COLORS,
        MASTER_ENABLED,
        STATUS_DIM_BRIGHTNESS,
        RUNNING_COLOR,
        RUNNING_WITHOUT_CALIBRATION_COLOR,
        INPUT_GLOW_COLOR,
        INPUT_GLOW_X_POS_COLOR,
        INPUT_GLOW_X_NEG_COLOR,
        INPUT_GLOW_Y_POS_COLOR,
        INPUT_GLOW_Y_NEG_COLOR,
        INPUT_GLOW_Z_POS_COLOR,
        INPUT_GLOW_Z_NEG_COLOR,
        INPUT_GLOW_RX_POS_COLOR,
        INPUT_GLOW_RX_NEG_COLOR,
        INPUT_GLOW_RY_POS_COLOR,
        INPUT_GLOW_RY_NEG_COLOR,
        INPUT_GLOW_RZ_POS_COLOR,
        INPUT_GLOW_RZ_NEG_COLOR,
        INPUT_GLOW_MIN_BRIGHTNESS,
        INPUT_GLOW_MAX_BRIGHTNESS,
        TRANSLATION_X_MAX,
        TRANSLATION_X_MIN,
        TRANSLATION_Y_MAX,
        TRANSLATION_Y_MIN,
        TRANSLATION_Z_MAX,
        TRANSLATION_Z_MIN,
        ROTATION_X_MAX,
        ROTATION_X_MIN,
        ROTATION_Y_MAX,
        ROTATION_Y_MIN,
        ROTATION_Z_MAX,
        ROTATION_Z_MIN,
        TRANSLATION_DEADZONE,
        ROTATION_DEADZONE,
        ISOLATION_CURVE_POWER,
        RESPONSE_CURVE,
        EKF_PROCESS_NOISE,
        EKF_SENSOR_NOISE,
        INACTIVITY_TIMEOUT_MS,
        AXIS_OUTPUT_LIMIT,
    };

    enum class Type : uint8_t {
        BOOLEAN,
        UINT8,
        RGB24,
        FLOAT32,
        UINT32,
        UINT16,
    };

    struct Value {
        Key key;
        Type type;
        uint32_t raw_value;
    };

    enum class ParseResult : uint8_t {
        VALID,
        INVALID_SYNTAX,
        UNKNOWN_KEY,
        INVALID_VALUE,
    };

    inline const char* name(Key key)
    {
        switch (key) {
            case Key::BRIGHTNESS:
                return "LED_BRIGHTNESS";
            case Key::INPUT_GLOW_EFFECT:
                return "LED_USE_INPUT_GLOW_EFFECT";
            case Key::INPUT_GLOW_USE_AXIS_COLORS:
                return "LED_INPUT_GLOW_USE_AXIS_COLORS";
            case Key::MASTER_ENABLED:
                return "LED_MASTER_ENABLED";
            case Key::STATUS_DIM_BRIGHTNESS:
                return "LED_STATUS_DIM_BRIGHTNESS";
            case Key::RUNNING_COLOR:
                return "LED_RUNNING_COLOR";
            case Key::RUNNING_WITHOUT_CALIBRATION_COLOR:
                return "LED_RUNNING_WITHOUT_CALIBRATION_COLOR";
            case Key::INPUT_GLOW_COLOR:
                return "LED_INPUT_GLOW_COLOR";
            case Key::INPUT_GLOW_X_POS_COLOR:
                return "LED_INPUT_GLOW_X_POS_COLOR";
            case Key::INPUT_GLOW_X_NEG_COLOR:
                return "LED_INPUT_GLOW_X_NEG_COLOR";
            case Key::INPUT_GLOW_Y_POS_COLOR:
                return "LED_INPUT_GLOW_Y_POS_COLOR";
            case Key::INPUT_GLOW_Y_NEG_COLOR:
                return "LED_INPUT_GLOW_Y_NEG_COLOR";
            case Key::INPUT_GLOW_Z_POS_COLOR:
                return "LED_INPUT_GLOW_Z_POS_COLOR";
            case Key::INPUT_GLOW_Z_NEG_COLOR:
                return "LED_INPUT_GLOW_Z_NEG_COLOR";
            case Key::INPUT_GLOW_RX_POS_COLOR:
                return "LED_INPUT_GLOW_RX_POS_COLOR";
            case Key::INPUT_GLOW_RX_NEG_COLOR:
                return "LED_INPUT_GLOW_RX_NEG_COLOR";
            case Key::INPUT_GLOW_RY_POS_COLOR:
                return "LED_INPUT_GLOW_RY_POS_COLOR";
            case Key::INPUT_GLOW_RY_NEG_COLOR:
                return "LED_INPUT_GLOW_RY_NEG_COLOR";
            case Key::INPUT_GLOW_RZ_POS_COLOR:
                return "LED_INPUT_GLOW_RZ_POS_COLOR";
            case Key::INPUT_GLOW_RZ_NEG_COLOR:
                return "LED_INPUT_GLOW_RZ_NEG_COLOR";
            case Key::INPUT_GLOW_MIN_BRIGHTNESS:
                return "LED_INPUT_GLOW_MIN_BRIGHTNESS";
            case Key::INPUT_GLOW_MAX_BRIGHTNESS:
                return "LED_INPUT_GLOW_MAX_BRIGHTNESS";
            case Key::TRANSLATION_X_MAX:
                return "NORMALIZATION_X_MAX";
            case Key::TRANSLATION_X_MIN:
                return "NORMALIZATION_X_MIN";
            case Key::TRANSLATION_Y_MAX:
                return "NORMALIZATION_Y_MAX";
            case Key::TRANSLATION_Y_MIN:
                return "NORMALIZATION_Y_MIN";
            case Key::TRANSLATION_Z_MAX:
                return "NORMALIZATION_Z_MAX";
            case Key::TRANSLATION_Z_MIN:
                return "NORMALIZATION_Z_MIN";
            case Key::ROTATION_X_MAX:
                return "NORMALIZATION_RX_MAX";
            case Key::ROTATION_X_MIN:
                return "NORMALIZATION_RX_MIN";
            case Key::ROTATION_Y_MAX:
                return "NORMALIZATION_RY_MAX";
            case Key::ROTATION_Y_MIN:
                return "NORMALIZATION_RY_MIN";
            case Key::ROTATION_Z_MAX:
                return "NORMALIZATION_RZ_MAX";
            case Key::ROTATION_Z_MIN:
                return "NORMALIZATION_RZ_MIN";
            case Key::TRANSLATION_DEADZONE:
                return "DEADZONE_TRANSLATION_THRESHOLD";
            case Key::ROTATION_DEADZONE:
                return "DEADZONE_ROTATION_THRESHOLD";
            case Key::ISOLATION_CURVE_POWER:
                return "ISOLATION_POWER";
            case Key::RESPONSE_CURVE:
                return "RESPONSE_CURVE_POWER";
            case Key::EKF_PROCESS_NOISE:
                return "EKF_PROCESS_NOISE_STD";
            case Key::EKF_SENSOR_NOISE:
                return "EKF_SENSOR_NOISE_STD";
            case Key::INACTIVITY_TIMEOUT_MS:
                return "RUNNING_STATE_INACTIVITY_TIMEOUT_MS";
            case Key::AXIS_OUTPUT_LIMIT:
                return "AXIS_LIMIT";
        }
        return "";
    }

    inline Type type(Key key)
    {
        switch (key) {
            case Key::INPUT_GLOW_EFFECT:
            case Key::INPUT_GLOW_USE_AXIS_COLORS:
            case Key::MASTER_ENABLED:
                return Type::BOOLEAN;
            case Key::BRIGHTNESS:
            case Key::STATUS_DIM_BRIGHTNESS:
            case Key::INPUT_GLOW_MIN_BRIGHTNESS:
            case Key::INPUT_GLOW_MAX_BRIGHTNESS:
                return Type::UINT8;
            case Key::RUNNING_COLOR:
            case Key::RUNNING_WITHOUT_CALIBRATION_COLOR:
            case Key::INPUT_GLOW_COLOR:
            case Key::INPUT_GLOW_X_POS_COLOR:
            case Key::INPUT_GLOW_X_NEG_COLOR:
            case Key::INPUT_GLOW_Y_POS_COLOR:
            case Key::INPUT_GLOW_Y_NEG_COLOR:
            case Key::INPUT_GLOW_Z_POS_COLOR:
            case Key::INPUT_GLOW_Z_NEG_COLOR:
            case Key::INPUT_GLOW_RX_POS_COLOR:
            case Key::INPUT_GLOW_RX_NEG_COLOR:
            case Key::INPUT_GLOW_RY_POS_COLOR:
            case Key::INPUT_GLOW_RY_NEG_COLOR:
            case Key::INPUT_GLOW_RZ_POS_COLOR:
            case Key::INPUT_GLOW_RZ_NEG_COLOR:
                return Type::RGB24;
            case Key::TRANSLATION_X_MAX:
            case Key::TRANSLATION_X_MIN:
            case Key::TRANSLATION_Y_MAX:
            case Key::TRANSLATION_Y_MIN:
            case Key::TRANSLATION_Z_MAX:
            case Key::TRANSLATION_Z_MIN:
            case Key::ROTATION_X_MAX:
            case Key::ROTATION_X_MIN:
            case Key::ROTATION_Y_MAX:
            case Key::ROTATION_Y_MIN:
            case Key::ROTATION_Z_MAX:
            case Key::ROTATION_Z_MIN:
            case Key::TRANSLATION_DEADZONE:
            case Key::ROTATION_DEADZONE:
            case Key::ISOLATION_CURVE_POWER:
            case Key::RESPONSE_CURVE:
            case Key::EKF_PROCESS_NOISE:
            case Key::EKF_SENSOR_NOISE:
                return Type::FLOAT32;
            case Key::INACTIVITY_TIMEOUT_MS:
                return Type::UINT32;
            case Key::AXIS_OUTPUT_LIMIT:
                return Type::UINT16;
        }
        return Type::UINT8;
    }

    inline bool inputGlowAxisColorIndex(Key key, uint8_t& index)
    {
        switch (key) {
            case Key::INPUT_GLOW_X_POS_COLOR:
                index = 0;
                return true;
            case Key::INPUT_GLOW_X_NEG_COLOR:
                index = 1;
                return true;
            case Key::INPUT_GLOW_Y_POS_COLOR:
                index = 2;
                return true;
            case Key::INPUT_GLOW_Y_NEG_COLOR:
                index = 3;
                return true;
            case Key::INPUT_GLOW_Z_POS_COLOR:
                index = 4;
                return true;
            case Key::INPUT_GLOW_Z_NEG_COLOR:
                index = 5;
                return true;
            case Key::INPUT_GLOW_RX_POS_COLOR:
                index = 6;
                return true;
            case Key::INPUT_GLOW_RX_NEG_COLOR:
                index = 7;
                return true;
            case Key::INPUT_GLOW_RY_POS_COLOR:
                index = 8;
                return true;
            case Key::INPUT_GLOW_RY_NEG_COLOR:
                index = 9;
                return true;
            case Key::INPUT_GLOW_RZ_POS_COLOR:
                index = 10;
                return true;
            case Key::INPUT_GLOW_RZ_NEG_COLOR:
                index = 11;
                return true;
            default:
                return false;
        }
    }

    inline bool isValidGlowBrightness(uint8_t minimum, uint8_t base, uint8_t maximum)
    {
        return minimum <= base && base <= maximum;
    }

    inline bool isValidTranslationNormalization(float value)
    {
        return value >= 0.1f && value <= 100.0f;
    }

    inline bool isValidFloatParameter(Key key, float value)
    {
        switch (key) {
            case Key::TRANSLATION_X_MAX:
            case Key::TRANSLATION_X_MIN:
            case Key::TRANSLATION_Y_MAX:
            case Key::TRANSLATION_Y_MIN:
            case Key::TRANSLATION_Z_MAX:
            case Key::TRANSLATION_Z_MIN:
                return isValidTranslationNormalization(value);
            case Key::ROTATION_X_MAX:
            case Key::ROTATION_X_MIN:
            case Key::ROTATION_Y_MAX:
            case Key::ROTATION_Y_MIN:
            case Key::ROTATION_Z_MAX:
            case Key::ROTATION_Z_MIN:
                return value >= 0.1f && value <= 180.0f;
            case Key::TRANSLATION_DEADZONE:
            case Key::ROTATION_DEADZONE:
                return value >= 0.0f && value <= 0.95f;
            case Key::ISOLATION_CURVE_POWER:
            case Key::RESPONSE_CURVE:
                // 0.5 to 5 in steps of 0.5: these need only multiplications and one square root.
                return value >= 0.5f && value <= 5.0f && value * 2.0f == static_cast<float>(static_cast<int>(value * 2.0f));
            case Key::EKF_PROCESS_NOISE:
            case Key::EKF_SENSOR_NOISE:
                return value > 0.0f && value <= 100.0f;
            default:
                return false;
        }
    }

    inline bool isValidUint32Parameter(Key key, uint32_t value)
    {
        return key == Key::INACTIVITY_TIMEOUT_MS && value <= 3600000u;
    }

    inline bool isValidUint16Parameter(Key key, uint16_t value)
    {
        return key == Key::AXIS_OUTPUT_LIMIT && value >= 1 && value <= 350;
    }

    inline bool parseKey(const char* text, size_t length, Key& key)
    {
        for (uint8_t candidate = 0; candidate <= static_cast<uint8_t>(Key::AXIS_OUTPUT_LIMIT); ++candidate) {
            const Key current = static_cast<Key>(candidate);
            const char* current_name = name(current);
            if (strlen(current_name) == length && memcmp(text, current_name, length) == 0) {
                key = current;
                return true;
            }
        }
        return false;
    }

    inline bool parseU8(const char* text, uint8_t& value)
    {
        if (text == nullptr || *text == '\0') {
            return false;
        }

        uint16_t parsed = 0;
        for (const char* current = text; *current != '\0'; ++current) {
            if (*current < '0' || *current > '9') {
                return false;
            }
            const uint8_t digit = static_cast<uint8_t>(*current - '0');
            if (parsed > (UINT8_MAX - digit) / 10) {
                return false;
            }
            parsed = static_cast<uint16_t>(parsed * 10 + digit);
        }

        value = static_cast<uint8_t>(parsed);
        return true;
    }

    inline bool parseU32(const char* text, uint32_t& value)
    {
        if (text == nullptr || *text == '\0') {
            return false;
        }

        uint32_t parsed = 0;
        for (const char* current = text; *current != '\0'; ++current) {
            if (*current < '0' || *current > '9') {
                return false;
            }
            const uint8_t digit = static_cast<uint8_t>(*current - '0');
            if (parsed > (UINT32_MAX - digit) / 10u) {
                return false;
            }
            parsed = parsed * 10u + digit;
        }

        value = parsed;
        return true;
    }

    inline bool parseU16(const char* text, uint16_t& value)
    {
        uint32_t parsed = 0;
        if (!parseU32(text, parsed) || parsed > UINT16_MAX) {
            return false;
        }
        value = static_cast<uint16_t>(parsed);
        return true;
    }

    inline bool parseRgb24(const char* text, uint32_t& value)
    {
        if (text == nullptr || strlen(text) != 6) {
            return false;
        }

        uint32_t parsed = 0;
        for (uint8_t i = 0; i < 6; ++i) {
            const char digit = text[i];
            uint8_t nibble;
            if (digit >= '0' && digit <= '9') {
                nibble = static_cast<uint8_t>(digit - '0');
            }
            else if (digit >= 'A' && digit <= 'F') {
                nibble = static_cast<uint8_t>(digit - 'A' + 10);
            }
            else if (digit >= 'a' && digit <= 'f') {
                nibble = static_cast<uint8_t>(digit - 'a' + 10);
            }
            else {
                return false;
            }
            parsed = (parsed << 4) | nibble;
        }

        value = parsed;
        return true;
    }

    inline bool parseFloatParameter(Key key, const char* text, float& value)
    {
        if (text == nullptr || *text == '\0') {
            return false;
        }

        bool has_digit = false;
        bool has_decimal = false;
        for (const char* current = text; *current != '\0'; ++current) {
            if (*current >= '0' && *current <= '9') {
                has_digit = true;
            }
            else if (*current == '.' && !has_decimal) {
                has_decimal = true;
            }
            else {
                return false;
            }
        }
        if (!has_digit) {
            return false;
        }

        double parsed = 0.0;
        bool fractional = false;
        double decimal_scale = 0.1;
        for (const char* current = text; *current != '\0'; ++current) {
            if (*current == '.') {
                fractional = true;
                continue;
            }

            const uint8_t digit = static_cast<uint8_t>(*current - '0');
            if (fractional) {
                parsed += digit * decimal_scale;
                decimal_scale *= 0.1;
            }
            else {
                parsed = parsed * 10.0 + digit;
                if (parsed > 360.0) {
                    return false;
                }
            }
        }
        const float parsed_float = static_cast<float>(parsed);
        if (!isValidFloatParameter(key, parsed_float)) {
            return false;
        }
        value = parsed_float;
        return true;
    }

    inline ParseResult parseAssignment(const char* text, Value& output)
    {
        if (text == nullptr) {
            return ParseResult::INVALID_SYNTAX;
        }

        const char* equals = strchr(text, '=');
        if (equals == nullptr || equals == text || equals[1] == '\0' || strchr(equals + 1, '=') != nullptr) {
            return ParseResult::INVALID_SYNTAX;
        }

        Key key;
        if (!parseKey(text, static_cast<size_t>(equals - text), key)) {
            return ParseResult::UNKNOWN_KEY;
        }

        uint32_t parsed_value = 0;
        const char* value_text = equals + 1;
        if (type(key) == Type::BOOLEAN) {
            if (value_text[0] != '0' && value_text[0] != '1') {
                return ParseResult::INVALID_VALUE;
            }
            if (value_text[1] != '\0') {
                return ParseResult::INVALID_VALUE;
            }
            parsed_value = static_cast<uint32_t>(value_text[0] - '0');
        }
        else if (type(key) == Type::UINT8) {
            uint8_t parsed_u8 = 0;
            if (!parseU8(value_text, parsed_u8)) {
                return ParseResult::INVALID_VALUE;
            }
            parsed_value = parsed_u8;
        }
        else if (type(key) == Type::UINT32) {
            if (!parseU32(value_text, parsed_value) || !isValidUint32Parameter(key, parsed_value)) {
                return ParseResult::INVALID_VALUE;
            }
        }
        else if (type(key) == Type::UINT16) {
            uint16_t parsed_u16 = 0;
            if (!parseU16(value_text, parsed_u16) || !isValidUint16Parameter(key, parsed_u16)) {
                return ParseResult::INVALID_VALUE;
            }
            parsed_value = parsed_u16;
        }
        else if (type(key) == Type::RGB24) {
            if (!parseRgb24(value_text, parsed_value)) {
                return ParseResult::INVALID_VALUE;
            }
        }
        else {
            float parsed_float = 0.0f;
            if (!parseFloatParameter(key, value_text, parsed_float)) {
                return ParseResult::INVALID_VALUE;
            }
            memcpy(&parsed_value, &parsed_float, sizeof(parsed_value));
        }

        output = {key, type(key), parsed_value};
        return ParseResult::VALID;
    }
}