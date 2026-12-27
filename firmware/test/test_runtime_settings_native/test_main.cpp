#include <string.h>
#include <unity.h>

#include "runtime_settings_parameter.h"
#include "runtime_settings_record.h"

namespace {
    using RuntimeSettingsParameter::Key;
    using RuntimeSettingsParameter::ParseResult;
    using RuntimeSettingsParameter::Type;
    using RuntimeSettingsParameter::Value;
    using RuntimeSettingsRecord::DecodeResult;
    using RuntimeSettingsRecord::Values;

    constexpr Values TEST_VALUES{
      37, false, true, 8, 0xFFFFFF, 0xFF6600, 0x00FFFF, 10, 255,
      2.1f, 2.2f, 3.1f, 3.2f, 1.1f, 1.2f, 6.5f, 6.4f, 6.3f, 6.2f, 5.5f, 5.4f,
      0.05f, 0.04f, 3.0f, 2.5f, 1.0f, 5.0f, 60000, 350, true,
      {0x100001, 0x100002, 0x200001, 0x200002, 0x300001, 0x300002,
       0x400001, 0x400002, 0x500001, 0x500002, 0x600001, 0x600002},
    };

    void make_valid_record(uint8_t* data, const Values& values)
    {
        TEST_ASSERT_TRUE(RuntimeSettingsRecord::encode(values, data, RuntimeSettingsRecord::FILE_SIZE));
    }

    void test_valid_record_roundtrip()
    {
        uint8_t record[RuntimeSettingsRecord::FILE_SIZE]{};
        make_valid_record(record, TEST_VALUES);

        Values actual{};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(DecodeResult::VALID), static_cast<int>(RuntimeSettingsRecord::decode(record, sizeof(record), actual)));
        TEST_ASSERT_EQUAL_UINT8(TEST_VALUES.led_brightness, actual.led_brightness);
        TEST_ASSERT_FALSE(actual.input_glow_enabled);
        TEST_ASSERT_TRUE(actual.led_master_enabled);
        TEST_ASSERT_EQUAL_UINT8(TEST_VALUES.led_status_dim_brightness, actual.led_status_dim_brightness);
        TEST_ASSERT_EQUAL_HEX32(TEST_VALUES.led_running_color, actual.led_running_color);
        TEST_ASSERT_EQUAL_HEX32(TEST_VALUES.led_running_without_calibration_color, actual.led_running_without_calibration_color);
        TEST_ASSERT_EQUAL_HEX32(TEST_VALUES.led_input_glow_color, actual.led_input_glow_color);
        TEST_ASSERT_TRUE(actual.input_glow_use_axis_colors);
        for (uint8_t i = 0; i < 12; ++i) {
            TEST_ASSERT_EQUAL_HEX32(TEST_VALUES.led_input_glow_axis_colors[i], actual.led_input_glow_axis_colors[i]);
        }
        TEST_ASSERT_EQUAL_UINT8(TEST_VALUES.led_input_glow_min_brightness, actual.led_input_glow_min_brightness);
        TEST_ASSERT_EQUAL_UINT8(TEST_VALUES.led_input_glow_max_brightness, actual.led_input_glow_max_brightness);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.normalization_x_max, actual.normalization_x_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.normalization_x_min, actual.normalization_x_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.normalization_y_max, actual.normalization_y_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.normalization_y_min, actual.normalization_y_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.normalization_z_max, actual.normalization_z_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.normalization_z_min, actual.normalization_z_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.normalization_rx_max, actual.normalization_rx_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.normalization_rx_min, actual.normalization_rx_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.normalization_ry_max, actual.normalization_ry_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.normalization_ry_min, actual.normalization_ry_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.normalization_rz_max, actual.normalization_rz_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.normalization_rz_min, actual.normalization_rz_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.deadzone_translation_threshold, actual.deadzone_translation_threshold);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.deadzone_rotation_threshold, actual.deadzone_rotation_threshold);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.isolation_power, actual.isolation_power);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.response_curve_power, actual.response_curve_power);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.ekf_process_noise_std, actual.ekf_process_noise_std);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.ekf_sensor_noise_std, actual.ekf_sensor_noise_std);
        TEST_ASSERT_EQUAL_UINT32(TEST_VALUES.inactivity_timeout_ms, actual.inactivity_timeout_ms);
        TEST_ASSERT_EQUAL_UINT16(TEST_VALUES.axis_limit, actual.axis_limit);
    }

    void test_unknown_version_with_valid_checksum_is_rejected()
    {
        uint8_t record[RuntimeSettingsRecord::FILE_SIZE]{};
        make_valid_record(record, TEST_VALUES);
        record[3] = static_cast<uint8_t>(RuntimeSettingsRecord::VERSION + 1);
        record[sizeof(record) - 1] = RuntimeSettingsRecord::checksum(record, sizeof(record) - 1);
        uint8_t original[RuntimeSettingsRecord::FILE_SIZE];
        memcpy(original, record, sizeof(record));

        Values output{12, true, false, 99, 1, 2, 3, 0, 255};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(DecodeResult::UNSUPPORTED_VERSION), static_cast<int>(RuntimeSettingsRecord::decode(record, sizeof(record), output)));
        TEST_ASSERT_EQUAL_UINT8_ARRAY(original, record, sizeof(record));
        TEST_ASSERT_EQUAL_UINT8(12, output.led_brightness);
        TEST_ASSERT_TRUE(output.input_glow_enabled);
        TEST_ASSERT_FALSE(output.led_master_enabled);
        TEST_ASSERT_EQUAL_UINT8(99, output.led_status_dim_brightness);
    }

    void test_previous_persistent_version_is_rejected()
    {
        uint8_t record[RuntimeSettingsRecord::FILE_SIZE]{};
        make_valid_record(record, TEST_VALUES);
        record[3] = 8;
        record[sizeof(record) - 1] = RuntimeSettingsRecord::checksum(record, sizeof(record) - 1);

        Values output{};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(DecodeResult::UNSUPPORTED_VERSION), static_cast<int>(RuntimeSettingsRecord::decode(record, sizeof(record), output)));
    }

    void test_corrupt_checksum_is_rejected()
    {
        uint8_t record[RuntimeSettingsRecord::FILE_SIZE]{};
        make_valid_record(record, TEST_VALUES);
        record[sizeof(record) - 1] ^= 0x01;

        Values output{0, true};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(DecodeResult::INVALID_CHECKSUM), static_cast<int>(RuntimeSettingsRecord::decode(record, sizeof(record), output)));
    }

    void test_truncated_record_is_rejected()
    {
        uint8_t record[RuntimeSettingsRecord::FILE_SIZE]{};
        make_valid_record(record, TEST_VALUES);

        Values output{0, true};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(DecodeResult::INVALID_SIZE), static_cast<int>(RuntimeSettingsRecord::decode(record, sizeof(record) - 1, output)));
    }

    void test_invalid_boolean_with_valid_checksum_is_rejected()
    {
        uint8_t record[RuntimeSettingsRecord::FILE_SIZE]{};
        make_valid_record(record, TEST_VALUES);
        record[6] = 2;
        record[sizeof(record) - 1] = RuntimeSettingsRecord::checksum(record, sizeof(record) - 1);

        Values output{0, true};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(DecodeResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsRecord::decode(record, sizeof(record), output)));
    }

    void test_invalid_palette_mode_with_valid_checksum_is_rejected()
    {
        uint8_t record[RuntimeSettingsRecord::FILE_SIZE]{};
        make_valid_record(record, TEST_VALUES);
        record[94] = 2;
        record[sizeof(record) - 1] = RuntimeSettingsRecord::checksum(record, sizeof(record) - 1);

        Values output{};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(DecodeResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsRecord::decode(record, sizeof(record), output)));
    }

    void test_invalid_magic_with_valid_checksum_is_rejected()
    {
        uint8_t record[RuntimeSettingsRecord::FILE_SIZE]{};
        make_valid_record(record, TEST_VALUES);
        record[0] = 'X';
        record[sizeof(record) - 1] = RuntimeSettingsRecord::checksum(record, sizeof(record) - 1);

        Values output{0, true};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(DecodeResult::INVALID_MAGIC), static_cast<int>(RuntimeSettingsRecord::decode(record, sizeof(record), output)));
    }

    void test_invalid_glow_brightness_record_is_rejected()
    {
        uint8_t record[RuntimeSettingsRecord::FILE_SIZE]{};
        make_valid_record(record, TEST_VALUES);
        record[18] = 38;
        record[sizeof(record) - 1] = RuntimeSettingsRecord::checksum(record, sizeof(record) - 1);

        Values output{};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(DecodeResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsRecord::decode(record, sizeof(record), output)));
    }

    void test_invalid_translation_normalization_record_is_rejected()
    {
        uint8_t record[RuntimeSettingsRecord::FILE_SIZE]{};
        make_valid_record(record, TEST_VALUES);
        memset(&record[20], 0, 4);
        record[sizeof(record) - 1] = RuntimeSettingsRecord::checksum(record, sizeof(record) - 1);

        Values output{};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(DecodeResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsRecord::decode(record, sizeof(record), output)));
    }

    void test_invalid_deadzone_record_is_rejected()
    {
        uint8_t record[RuntimeSettingsRecord::FILE_SIZE]{};
        make_valid_record(record, TEST_VALUES);
        RuntimeSettingsRecord::encodeFloat32(1.0f, &record[68]);
        record[sizeof(record) - 1] = RuntimeSettingsRecord::checksum(record, sizeof(record) - 1);

        Values output{};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(DecodeResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsRecord::decode(record, sizeof(record), output)));
    }

    void test_parse_u8_key_value_boundaries()
    {
        Value parsed{Key::INPUT_GLOW_EFFECT, Type::BOOLEAN, 0};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("LED_BRIGHTNESS=255", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(Key::BRIGHTNESS), static_cast<int>(parsed.key));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(Type::UINT8), static_cast<int>(parsed.type));
        TEST_ASSERT_EQUAL_UINT8(255, parsed.raw_value);

        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("LED_BRIGHTNESS=256", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("LED_BRIGHTNESS=999999999999999999999999999999999999", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("LED_BRIGHTNESS=-1", parsed)));
    }

    void test_parse_boolean_key_value()
    {
        Value parsed{Key::BRIGHTNESS, Type::UINT8, 40};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("LED_MASTER_ENABLED=0", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(Key::MASTER_ENABLED), static_cast<int>(parsed.key));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(Type::BOOLEAN), static_cast<int>(parsed.type));
        TEST_ASSERT_EQUAL_UINT8(0, parsed.raw_value);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("LED_MASTER_ENABLED=true", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("LED_INPUT_GLOW_USE_AXIS_COLORS=1", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(Key::INPUT_GLOW_USE_AXIS_COLORS), static_cast<int>(parsed.key));
    }

    void test_parse_rgb24_key_value()
    {
        Value parsed{Key::BRIGHTNESS, Type::UINT8, 40};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("LED_INPUT_GLOW_COLOR=00aBcD", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(Key::INPUT_GLOW_COLOR), static_cast<int>(parsed.key));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(Type::RGB24), static_cast<int>(parsed.type));
        TEST_ASSERT_EQUAL_HEX32(0x00ABCD, parsed.raw_value);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("LED_RUNNING_COLOR=FFFFFF", parsed)));
        TEST_ASSERT_EQUAL_HEX32(0xFFFFFF, parsed.raw_value);

        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("LED_INPUT_GLOW_COLOR=ABCDE", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("LED_INPUT_GLOW_COLOR=0000000", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("LED_INPUT_GLOW_COLOR=00GG00", parsed)));
    }

    void test_parse_all_signed_axis_glow_colors()
    {
        static constexpr const char* ASSIGNMENTS[] = {
          "LED_INPUT_GLOW_X_POS_COLOR=010203",
          "LED_INPUT_GLOW_X_NEG_COLOR=010203",
          "LED_INPUT_GLOW_Y_POS_COLOR=010203",
          "LED_INPUT_GLOW_Y_NEG_COLOR=010203",
          "LED_INPUT_GLOW_Z_POS_COLOR=010203",
          "LED_INPUT_GLOW_Z_NEG_COLOR=010203",
          "LED_INPUT_GLOW_RX_POS_COLOR=010203",
          "LED_INPUT_GLOW_RX_NEG_COLOR=010203",
          "LED_INPUT_GLOW_RY_POS_COLOR=010203",
          "LED_INPUT_GLOW_RY_NEG_COLOR=010203",
          "LED_INPUT_GLOW_RZ_POS_COLOR=010203",
          "LED_INPUT_GLOW_RZ_NEG_COLOR=010203",
        };
        for (uint8_t i = 0; i < 12; ++i) {
            Value parsed{Key::BRIGHTNESS, Type::UINT8, 0};
            TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment(ASSIGNMENTS[i], parsed)));
            TEST_ASSERT_EQUAL_INT(static_cast<int>(Type::RGB24), static_cast<int>(parsed.type));
            TEST_ASSERT_EQUAL_HEX32(0x010203, parsed.raw_value);
            uint8_t index = 255;
            TEST_ASSERT_TRUE(RuntimeSettingsParameter::inputGlowAxisColorIndex(parsed.key, index));
            TEST_ASSERT_EQUAL_UINT8(i, index);
        }
    }

    void test_parse_translation_normalization_float32()
    {
        Value parsed{Key::BRIGHTNESS, Type::UINT8, 40};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("NORMALIZATION_X_MAX=1.25", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(Key::TRANSLATION_X_MAX), static_cast<int>(parsed.key));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(Type::FLOAT32), static_cast<int>(parsed.type));
        float actual = 0.0f;
        memcpy(&actual, &parsed.raw_value, sizeof(actual));
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, 1.25f, actual);

        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("NORMALIZATION_Z_MIN=100", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("NORMALIZATION_Y_MIN=0.1", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("NORMALIZATION_X_MIN=0", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("NORMALIZATION_Y_MAX=100.1", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("NORMALIZATION_Z_MAX=1e2", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("NORMALIZATION_Z_MIN=nan", parsed)));
    }

    void test_parse_rotation_postprocessing_and_ekf_float_boundaries()
    {
        Value parsed{Key::BRIGHTNESS, Type::UINT8, 40};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("NORMALIZATION_RX_MAX=180", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("DEADZONE_TRANSLATION_THRESHOLD=0", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("DEADZONE_ROTATION_THRESHOLD=0.95", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("ISOLATION_POWER=0.5", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("ISOLATION_POWER=3.5", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("RESPONSE_CURVE_POWER=5", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("EKF_PROCESS_NOISE_STD=0.0001", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("EKF_SENSOR_NOISE_STD=100", parsed)));

        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("NORMALIZATION_RZ_MIN=0", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("DEADZONE_TRANSLATION_THRESHOLD=1", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("ISOLATION_POWER=1.75", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("RESPONSE_CURVE_POWER=5.5", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("EKF_PROCESS_NOISE_STD=0", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("EKF_SENSOR_NOISE_STD=100.1", parsed)));
    }

    void test_parse_inactivity_timeout_uint32_boundaries()
    {
        Value parsed{Key::BRIGHTNESS, Type::UINT8, 40};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("RUNNING_STATE_INACTIVITY_TIMEOUT_MS=0", parsed)));
        TEST_ASSERT_EQUAL_UINT32(0, parsed.raw_value);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(Type::UINT32), static_cast<int>(parsed.type));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("RUNNING_STATE_INACTIVITY_TIMEOUT_MS=3600000", parsed)));
        TEST_ASSERT_EQUAL_UINT32(3600000, parsed.raw_value);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("RUNNING_STATE_INACTIVITY_TIMEOUT_MS=3600001", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("RUNNING_STATE_INACTIVITY_TIMEOUT_MS=4294967296", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("RUNNING_STATE_INACTIVITY_TIMEOUT_MS=-1", parsed)));
    }

    void test_parse_axis_limit_uint16_boundaries()
    {
        Value parsed{Key::BRIGHTNESS, Type::UINT8, 40};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("AXIS_LIMIT=1", parsed)));
        TEST_ASSERT_EQUAL_UINT32(1, parsed.raw_value);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(Type::UINT16), static_cast<int>(parsed.type));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::VALID), static_cast<int>(RuntimeSettingsParameter::parseAssignment("AXIS_LIMIT=350", parsed)));
        TEST_ASSERT_EQUAL_UINT32(350, parsed.raw_value);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("AXIS_LIMIT=0", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_VALUE), static_cast<int>(RuntimeSettingsParameter::parseAssignment("AXIS_LIMIT=351", parsed)));
    }

    void test_glow_brightness_range_includes_base()
    {
        TEST_ASSERT_TRUE(RuntimeSettingsParameter::isValidGlowBrightness(0, 40, 255));
        TEST_ASSERT_TRUE(RuntimeSettingsParameter::isValidGlowBrightness(40, 40, 40));
        TEST_ASSERT_FALSE(RuntimeSettingsParameter::isValidGlowBrightness(41, 40, 255));
        TEST_ASSERT_FALSE(RuntimeSettingsParameter::isValidGlowBrightness(10, 40, 39));
    }

    void test_parse_unknown_key_and_malformed_assignment_without_mutation()
    {
        Value parsed{Key::MASTER_ENABLED, Type::BOOLEAN, 1};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::UNKNOWN_KEY), static_cast<int>(RuntimeSettingsParameter::parseAssignment("UNKNOWN_KEY=1", parsed)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(Key::MASTER_ENABLED), static_cast<int>(parsed.key));
        TEST_ASSERT_EQUAL_UINT8(1, parsed.raw_value);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(ParseResult::INVALID_SYNTAX), static_cast<int>(RuntimeSettingsParameter::parseAssignment("LED_BRIGHTNESS=1=2", parsed)));
        TEST_ASSERT_EQUAL_UINT8(1, parsed.raw_value);
    }
}

int main()
{
    UNITY_BEGIN();
    RUN_TEST(test_valid_record_roundtrip);
    RUN_TEST(test_unknown_version_with_valid_checksum_is_rejected);
    RUN_TEST(test_previous_persistent_version_is_rejected);
    RUN_TEST(test_corrupt_checksum_is_rejected);
    RUN_TEST(test_truncated_record_is_rejected);
    RUN_TEST(test_invalid_boolean_with_valid_checksum_is_rejected);
    RUN_TEST(test_invalid_palette_mode_with_valid_checksum_is_rejected);
    RUN_TEST(test_invalid_magic_with_valid_checksum_is_rejected);
    RUN_TEST(test_invalid_glow_brightness_record_is_rejected);
    RUN_TEST(test_invalid_translation_normalization_record_is_rejected);
    RUN_TEST(test_invalid_deadzone_record_is_rejected);
    RUN_TEST(test_parse_u8_key_value_boundaries);
    RUN_TEST(test_parse_boolean_key_value);
    RUN_TEST(test_parse_rgb24_key_value);
    RUN_TEST(test_parse_all_signed_axis_glow_colors);
    RUN_TEST(test_parse_translation_normalization_float32);
    RUN_TEST(test_parse_rotation_postprocessing_and_ekf_float_boundaries);
    RUN_TEST(test_parse_inactivity_timeout_uint32_boundaries);
    RUN_TEST(test_parse_axis_limit_uint16_boundaries);
    RUN_TEST(test_glow_brightness_range_includes_base);
    RUN_TEST(test_parse_unknown_key_and_malformed_assignment_without_mutation);
    return UNITY_END();
}