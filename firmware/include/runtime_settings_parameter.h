#pragma once

#include <stddef.h>
#include <stdint.h>
#include <string.h>

namespace RuntimeSettingsParameter {
    enum class Key : uint8_t {
        BRIGHTNESS,
        INPUT_GLOW_EFFECT,
        MASTER_ENABLED,
        STATUS_DIM_BRIGHTNESS,
        RUNNING_COLOR,
        RUNNING_WITHOUT_CALIBRATION_COLOR,
        INPUT_GLOW_COLOR,
        INPUT_GLOW_MIN_BRIGHTNESS,
        INPUT_GLOW_MAX_BRIGHTNESS,
        TRANSLATION_X_MAX,
        TRANSLATION_X_MIN,
        TRANSLATION_Y_MAX,
        TRANSLATION_Y_MIN,
        TRANSLATION_Z_MAX,
        TRANSLATION_Z_MIN,
    };

    enum class Type : uint8_t {
        BOOLEAN,
        UINT8,
        RGB24,
        FLOAT32,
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
        }
        return "";
    }

    inline Type type(Key key)
    {
        switch (key) {
            case Key::INPUT_GLOW_EFFECT:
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
                return Type::RGB24;
            case Key::TRANSLATION_X_MAX:
            case Key::TRANSLATION_X_MIN:
            case Key::TRANSLATION_Y_MAX:
            case Key::TRANSLATION_Y_MIN:
            case Key::TRANSLATION_Z_MAX:
            case Key::TRANSLATION_Z_MIN:
                return Type::FLOAT32;
        }
        return Type::UINT8;
    }

    inline bool isValidGlowBrightness(uint8_t minimum, uint8_t base, uint8_t maximum)
    {
        return minimum <= base && base <= maximum;
    }

    inline bool isValidTranslationNormalization(float value)
    {
        return value >= 0.1f && value <= 100.0f;
    }

    inline bool parseKey(const char* text, size_t length, Key& key)
    {
        for (uint8_t candidate = 0; candidate <= static_cast<uint8_t>(Key::TRANSLATION_Z_MIN); ++candidate) {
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

    inline bool parseTranslationNormalization(const char* text, float& value)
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

        float parsed = 0.0f;
        bool fractional = false;
        float decimal_scale = 0.1f;
        for (const char* current = text; *current != '\0'; ++current) {
            if (*current == '.') {
                fractional = true;
                continue;
            }

            const uint8_t digit = static_cast<uint8_t>(*current - '0');
            if (fractional) {
                parsed += digit * decimal_scale;
                decimal_scale *= 0.1f;
            }
            else {
                parsed = parsed * 10.0f + digit;
                if (parsed > 100.0f) {
                    return false;
                }
            }
        }
        if (!isValidTranslationNormalization(parsed)) {
            return false;
        }
        value = parsed;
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
        else if (type(key) == Type::RGB24) {
            if (!parseRgb24(value_text, parsed_value)) {
                return ParseResult::INVALID_VALUE;
            }
        }
        else {
            float parsed_float = 0.0f;
            if (!parseTranslationNormalization(value_text, parsed_float)) {
                return ParseResult::INVALID_VALUE;
            }
            memcpy(&parsed_value, &parsed_float, sizeof(parsed_value));
        }

        output = {key, type(key), parsed_value};
        return ParseResult::VALID;
    }
}