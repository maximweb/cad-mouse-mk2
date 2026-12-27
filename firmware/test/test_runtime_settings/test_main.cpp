#include <Arduino.h>
#include <LittleFS.h>
#include <string.h>
#include <unity.h>

#include "filesystem_manager.h"
#include "runtime_settings.h"
#include "runtime_settings_record.h"

namespace {
    constexpr char SETTINGS_PATH[] = "/runtime_settings.bin";
    constexpr char SETTINGS_TEMP_PATH[] = "/runtime_settings.tmp";
    constexpr size_t MAX_RECORD_SIZE = RuntimeSettingsRecord::FILE_SIZE;

    uint8_t checksum(const uint8_t* data, size_t length)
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

    bool read_record(uint8_t* data, size_t capacity, size_t* length)
    {
        File file = LittleFS.open(SETTINGS_PATH, "r");
        if (!file) {
            return false;
        }

        *length = file.size();
        const bool fits = *length <= capacity;
        const size_t bytes_read = fits ? file.read(data, *length) : 0;
        file.close();
        return fits && bytes_read == *length;
    }

    bool write_record(const uint8_t* data, size_t length)
    {
        File file = LittleFS.open(SETTINGS_PATH, "w");
        if (!file) {
            return false;
        }

        const size_t bytes_written = file.write(data, length);
        file.close();
        return bytes_written == length;
    }

    bool make_valid_record(uint8_t* data, size_t* length)
    {
        if (LittleFS.exists(SETTINGS_PATH) && !LittleFS.remove(SETTINGS_PATH)) {
            return false;
        }

        if (!RuntimeSettings::instance().begin()) {
            return false;
        }

        return read_record(data, MAX_RECORD_SIZE, length);
    }

    bool record_matches(const uint8_t* expected, size_t expected_length)
    {
        uint8_t actual[MAX_RECORD_SIZE]{};
        size_t actual_length = 0;
        return read_record(actual, sizeof(actual), &actual_length) && actual_length == expected_length && memcmp(actual, expected, expected_length) == 0;
    }

    void assert_defaults()
    {
        RuntimeSettings& settings = RuntimeSettings::instance();
        const RuntimeSettings::RuntimeConfig snapshot = settings.snapshot();
        const uint32_t expected_axis_colors[12] = {
          0xB25959, 0x59B2B2, 0xB28559, 0x5985B2,
          0xB2B259, 0x5959B2, 0x85B259, 0x8559B2,
          0x59B259, 0xB259B2, 0x59B285, 0xB25985,
        };
        TEST_ASSERT_EQUAL_UINT8(LED_BRIGHTNESS, settings.ledBrightness());
        TEST_ASSERT_EQUAL_UINT8(LED_USE_INPUT_GLOW_EFFECT ? 1 : 0, settings.inputGlowEnabled() ? 1 : 0);
        TEST_ASSERT_EQUAL_UINT8(LED_MASTER_ENABLED ? 1 : 0, settings.ledMasterEnabled() ? 1 : 0);
        TEST_ASSERT_EQUAL_UINT8(LED_STATUS_DIM_BRIGHTNESS, settings.ledStatusDimBrightness());
        TEST_ASSERT_EQUAL_HEX32(LED_RUNNING_COLOR, settings.ledRunningColor());
        TEST_ASSERT_EQUAL_HEX32(LED_RUNNING_WITHOUT_CALIBRATION_COLOR, settings.ledRunningWithoutCalibrationColor());
        TEST_ASSERT_EQUAL_HEX32(LED_INPUT_GLOW_COLOR, settings.ledInputGlowColor());
        TEST_ASSERT_FALSE(snapshot.input_glow_use_axis_colors);
        for (uint8_t i = 0; i < 12; ++i) {
            TEST_ASSERT_EQUAL_HEX32(expected_axis_colors[i], snapshot.led_input_glow_axis_colors[i]);
        }
        TEST_ASSERT_EQUAL_UINT8(LED_INPUT_GLOW_MIN_BRIGHTNESS, settings.ledInputGlowMinBrightness());
        TEST_ASSERT_EQUAL_UINT8(LED_INPUT_GLOW_MAX_BRIGHTNESS, settings.ledInputGlowMaxBrightness());
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_X_MAX, settings.snapshot().normalization_x_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_X_MIN, settings.snapshot().normalization_x_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_Y_MAX, settings.snapshot().normalization_y_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_Y_MIN, settings.snapshot().normalization_y_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_Z_MAX, settings.snapshot().normalization_z_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_Z_MIN, settings.snapshot().normalization_z_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_RX_MAX, settings.snapshot().normalization_rx_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_RX_MIN, settings.snapshot().normalization_rx_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_RY_MAX, settings.snapshot().normalization_ry_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_RY_MIN, settings.snapshot().normalization_ry_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_RZ_MAX, settings.snapshot().normalization_rz_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_RZ_MIN, settings.snapshot().normalization_rz_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, DEADZONE_TRANSLATION_THRESHOLD, settings.snapshot().deadzone_translation_threshold);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, DEADZONE_ROTATION_THRESHOLD, settings.snapshot().deadzone_rotation_threshold);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, ISOLATION_POWER, settings.snapshot().isolation_power);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, RESPONSE_CURVE_POWER, settings.snapshot().response_curve_power);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, EKF_PROCESS_NOISE_STD, settings.snapshot().ekf_process_noise_std);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, EKF_SENSOR_NOISE_STD, settings.snapshot().ekf_sensor_noise_std);
        TEST_ASSERT_EQUAL_UINT32(RUNNING_STATE_INACTIVITY_TIMEOUT_MS, settings.snapshot().running_state_inactivity_timeout_ms);
        TEST_ASSERT_EQUAL_UINT16(AXIS_LIMIT, settings.snapshot().axis_limit);
    }

    void test_unknown_version_uses_defaults_and_preserves_file()
    {
        TEST_ASSERT_TRUE(FilesystemManager::begin());

        uint8_t record[MAX_RECORD_SIZE]{};
        size_t length = 0;
        TEST_ASSERT_TRUE(make_valid_record(record, &length));
        TEST_ASSERT_EQUAL_UINT(RuntimeSettingsRecord::FILE_SIZE, length);

        record[3] = 0xFF;
        record[length - 1] = checksum(record, length - 1);
        TEST_ASSERT_TRUE(write_record(record, length));

        TEST_ASSERT_FALSE(RuntimeSettings::instance().begin());
        assert_defaults();
        TEST_ASSERT_TRUE(record_matches(record, length));
    }

    void test_bad_checksum_uses_defaults_and_preserves_file()
    {
        TEST_ASSERT_TRUE(FilesystemManager::begin());

        uint8_t record[MAX_RECORD_SIZE]{};
        size_t length = 0;
        TEST_ASSERT_TRUE(make_valid_record(record, &length));

        record[length - 1] ^= 0x01;
        TEST_ASSERT_TRUE(write_record(record, length));

        TEST_ASSERT_FALSE(RuntimeSettings::instance().begin());
        assert_defaults();
        TEST_ASSERT_TRUE(record_matches(record, length));
    }

    void test_truncated_record_uses_defaults_and_preserves_file()
    {
        TEST_ASSERT_TRUE(FilesystemManager::begin());

        uint8_t record[MAX_RECORD_SIZE]{};
        size_t length = 0;
        TEST_ASSERT_TRUE(make_valid_record(record, &length));
        TEST_ASSERT_GREATER_THAN_UINT(0, length);

        --length;
        TEST_ASSERT_TRUE(write_record(record, length));

        TEST_ASSERT_FALSE(RuntimeSettings::instance().begin());
        assert_defaults();
        TEST_ASSERT_TRUE(record_matches(record, length));
    }

    void test_invalid_boolean_uses_defaults_and_preserves_file()
    {
        TEST_ASSERT_TRUE(FilesystemManager::begin());

        uint8_t record[MAX_RECORD_SIZE]{};
        size_t length = 0;
        TEST_ASSERT_TRUE(make_valid_record(record, &length));
        TEST_ASSERT_GREATER_THAN_UINT(6, length);

        record[6] = 2;
        record[length - 1] = checksum(record, length - 1);
        TEST_ASSERT_TRUE(write_record(record, length));

        TEST_ASSERT_FALSE(RuntimeSettings::instance().begin());
        assert_defaults();
        TEST_ASSERT_TRUE(record_matches(record, length));
    }

    void test_verified_temporary_record_is_recovered_when_primary_is_missing()
    {
        TEST_ASSERT_TRUE(FilesystemManager::begin());

        uint8_t record[RuntimeSettingsRecord::FILE_SIZE]{};
        size_t length = 0;
        TEST_ASSERT_TRUE(make_valid_record(record, &length));
        TEST_ASSERT_EQUAL_UINT(RuntimeSettingsRecord::FILE_SIZE, length);
        TEST_ASSERT_TRUE(LittleFS.rename(SETTINGS_PATH, SETTINGS_TEMP_PATH));
        TEST_ASSERT_FALSE(LittleFS.exists(SETTINGS_PATH));

        TEST_ASSERT_TRUE(RuntimeSettings::instance().begin());
        TEST_ASSERT_TRUE(LittleFS.exists(SETTINGS_PATH));
        TEST_ASSERT_FALSE(LittleFS.exists(SETTINGS_TEMP_PATH));

        RuntimeSettingsRecord::Values values{};
        TEST_ASSERT_TRUE(read_record(record, sizeof(record), &length));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettingsRecord::DecodeResult::VALID), static_cast<int>(RuntimeSettingsRecord::decode(record, length, values)));
    }

    void test_parameter_set_is_persisted_synchronously()
    {
        TEST_ASSERT_TRUE(FilesystemManager::begin());

        uint8_t record[MAX_RECORD_SIZE]{};
        size_t length = 0;
        TEST_ASSERT_TRUE(make_valid_record(record, &length));

        RuntimeSettings& settings = RuntimeSettings::instance();
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::APPLIED), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::BRIGHTNESS, 41)));

        RuntimeSettingsRecord::Values values{};
        TEST_ASSERT_TRUE(read_record(record, sizeof(record), &length));
        TEST_ASSERT_EQUAL_UINT(RuntimeSettingsRecord::FILE_SIZE, length);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettingsRecord::DecodeResult::VALID), static_cast<int>(RuntimeSettingsRecord::decode(record, length, values)));
        TEST_ASSERT_EQUAL_UINT8(41, values.led_brightness);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::APPLIED), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::INPUT_GLOW_USE_AXIS_COLORS, 1)));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::APPLIED), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::INPUT_GLOW_X_POS_COLOR, 0x123456)));
        uint32_t axis_color = 0;
        TEST_ASSERT_TRUE(settings.getParameter(RuntimeSettingsParameter::Key::INPUT_GLOW_X_POS_COLOR, axis_color));
        TEST_ASSERT_EQUAL_HEX32(0x123456, axis_color);
        TEST_ASSERT_TRUE(read_record(record, sizeof(record), &length));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettingsRecord::DecodeResult::VALID), static_cast<int>(RuntimeSettingsRecord::decode(record, length, values)));
        TEST_ASSERT_TRUE(values.input_glow_use_axis_colors);
        TEST_ASSERT_EQUAL_HEX32(0x123456, values.led_input_glow_axis_colors[0]);
    }

    void test_setting_default_repairs_invalid_record()
    {
        TEST_ASSERT_TRUE(FilesystemManager::begin());

        uint8_t record[MAX_RECORD_SIZE]{};
        size_t length = 0;
        TEST_ASSERT_TRUE(make_valid_record(record, &length));
        record[3] = 0xFF;
        record[length - 1] = checksum(record, length - 1);
        TEST_ASSERT_TRUE(write_record(record, length));

        TEST_ASSERT_FALSE(RuntimeSettings::instance().begin());
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::APPLIED), static_cast<int>(RuntimeSettings::instance().setParameter(RuntimeSettingsParameter::Key::BRIGHTNESS, LED_BRIGHTNESS)));

        RuntimeSettingsRecord::Values values{};
        TEST_ASSERT_TRUE(read_record(record, sizeof(record), &length));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettingsRecord::DecodeResult::VALID), static_cast<int>(RuntimeSettingsRecord::decode(record, length, values)));
        TEST_ASSERT_EQUAL_UINT8(LED_BRIGHTNESS, values.led_brightness);
    }

    void test_rgb_set_persists_and_invalid_glow_range_is_atomic()
    {
        TEST_ASSERT_TRUE(FilesystemManager::begin());

        uint8_t before[MAX_RECORD_SIZE]{};
        size_t before_length = 0;
        TEST_ASSERT_TRUE(make_valid_record(before, &before_length));

        RuntimeSettings& settings = RuntimeSettings::instance();
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::INVALID_VALUE), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::INPUT_GLOW_MIN_BRIGHTNESS, 41)));
        TEST_ASSERT_EQUAL_UINT8(LED_INPUT_GLOW_MIN_BRIGHTNESS, settings.ledInputGlowMinBrightness());
        TEST_ASSERT_TRUE(record_matches(before, before_length));

        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::INVALID_VALUE), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::RUNNING_COLOR, 0x1000000)));
        TEST_ASSERT_EQUAL_HEX32(LED_RUNNING_COLOR, settings.ledRunningColor());
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::INVALID_VALUE), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::INPUT_GLOW_X_POS_COLOR, 0x1000000)));

        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::APPLIED), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::RUNNING_COLOR, 0x123456)));
        RuntimeSettingsRecord::Values values{};
        uint8_t after[MAX_RECORD_SIZE]{};
        size_t after_length = 0;
        TEST_ASSERT_TRUE(read_record(after, sizeof(after), &after_length));
        TEST_ASSERT_EQUAL_UINT(RuntimeSettingsRecord::FILE_SIZE, after_length);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettingsRecord::DecodeResult::VALID), static_cast<int>(RuntimeSettingsRecord::decode(after, after_length, values)));
        TEST_ASSERT_EQUAL_HEX32(0x123456, values.led_running_color);
    }

    void test_translation_normalization_set_persists_and_invalid_value_is_atomic()
    {
        TEST_ASSERT_TRUE(FilesystemManager::begin());

        uint8_t before[MAX_RECORD_SIZE]{};
        size_t before_length = 0;
        TEST_ASSERT_TRUE(make_valid_record(before, &before_length));

        RuntimeSettings& settings = RuntimeSettings::instance();
        uint32_t invalid_value = 0;
        const float too_small = 0.05f;
        memcpy(&invalid_value, &too_small, sizeof(invalid_value));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::INVALID_VALUE), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::TRANSLATION_X_MAX, invalid_value)));
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_X_MAX, settings.snapshot().normalization_x_max);
        TEST_ASSERT_TRUE(record_matches(before, before_length));

        const float new_value = 2.75f;
        uint32_t encoded_value = 0;
        memcpy(&encoded_value, &new_value, sizeof(encoded_value));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::APPLIED), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::TRANSLATION_X_MAX, encoded_value)));
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, new_value, settings.snapshot().normalization_x_max);

        RuntimeSettingsRecord::Values values{};
        uint8_t after[MAX_RECORD_SIZE]{};
        size_t after_length = 0;
        TEST_ASSERT_TRUE(read_record(after, sizeof(after), &after_length));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettingsRecord::DecodeResult::VALID), static_cast<int>(RuntimeSettingsRecord::decode(after, after_length, values)));
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, new_value, values.normalization_x_max);
    }

    void test_motion_settings_set_persists_and_invalid_value_is_atomic()
    {
        TEST_ASSERT_TRUE(FilesystemManager::begin());

        uint8_t before[MAX_RECORD_SIZE]{};
        size_t before_length = 0;
        TEST_ASSERT_TRUE(make_valid_record(before, &before_length));

        RuntimeSettings& settings = RuntimeSettings::instance();
        uint32_t invalid_value = 0;
        const float invalid_deadzone = 1.0f;
        memcpy(&invalid_value, &invalid_deadzone, sizeof(invalid_value));
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::INVALID_VALUE), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::TRANSLATION_DEADZONE, invalid_value)));
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, DEADZONE_TRANSLATION_THRESHOLD, settings.snapshot().deadzone_translation_threshold);
        TEST_ASSERT_TRUE(record_matches(before, before_length));

        const RuntimeSettingsParameter::Key keys[] = {
          RuntimeSettingsParameter::Key::ROTATION_X_MAX,
          RuntimeSettingsParameter::Key::TRANSLATION_DEADZONE,
          RuntimeSettingsParameter::Key::ISOLATION_CURVE_POWER,
          RuntimeSettingsParameter::Key::EKF_PROCESS_NOISE,
          RuntimeSettingsParameter::Key::EKF_SENSOR_NOISE,
        };
        const float new_values[] = {7.5f, 0.1f, 2.0f, 2.0f, 6.0f};
        for (size_t index = 0; index < sizeof(keys) / sizeof(keys[0]); ++index) {
            uint32_t encoded_value = 0;
            memcpy(&encoded_value, &new_values[index], sizeof(encoded_value));
            TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::APPLIED), static_cast<int>(settings.setParameter(keys[index], encoded_value)));
        }

        RuntimeSettingsRecord::Values values{};
        uint8_t after[MAX_RECORD_SIZE]{};
        size_t after_length = 0;
        TEST_ASSERT_TRUE(read_record(after, sizeof(after), &after_length));
        TEST_ASSERT_EQUAL_UINT(RuntimeSettingsRecord::FILE_SIZE, after_length);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettingsRecord::DecodeResult::VALID), static_cast<int>(RuntimeSettingsRecord::decode(after, after_length, values)));
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, 7.5f, values.normalization_rx_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, 0.1f, values.deadzone_translation_threshold);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, 2.0f, values.isolation_power);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, 2.0f, values.ekf_process_noise_std);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, 6.0f, values.ekf_sensor_noise_std);
    }

    void test_inactivity_timeout_set_persists_and_invalid_value_is_atomic()
    {
        TEST_ASSERT_TRUE(FilesystemManager::begin());

        uint8_t before[MAX_RECORD_SIZE]{};
        size_t before_length = 0;
        TEST_ASSERT_TRUE(make_valid_record(before, &before_length));

        RuntimeSettings& settings = RuntimeSettings::instance();
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::APPLIED), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::INACTIVITY_TIMEOUT_MS, 0)));
        TEST_ASSERT_EQUAL_UINT32(0, settings.snapshot().running_state_inactivity_timeout_ms);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::INVALID_VALUE), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::INACTIVITY_TIMEOUT_MS, 3600001)));
        TEST_ASSERT_EQUAL_UINT32(0, settings.snapshot().running_state_inactivity_timeout_ms);

        RuntimeSettingsRecord::Values values{};
        uint8_t after[MAX_RECORD_SIZE]{};
        size_t after_length = 0;
        TEST_ASSERT_TRUE(read_record(after, sizeof(after), &after_length));
        TEST_ASSERT_EQUAL_UINT(RuntimeSettingsRecord::FILE_SIZE, after_length);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettingsRecord::DecodeResult::VALID), static_cast<int>(RuntimeSettingsRecord::decode(after, after_length, values)));
        TEST_ASSERT_EQUAL_UINT32(0, values.inactivity_timeout_ms);
        TEST_ASSERT_FALSE(record_matches(before, before_length));
    }

    void test_axis_limit_set_persists_and_invalid_value_is_atomic()
    {
        TEST_ASSERT_TRUE(FilesystemManager::begin());

        uint8_t before[MAX_RECORD_SIZE]{};
        size_t before_length = 0;
        TEST_ASSERT_TRUE(make_valid_record(before, &before_length));

        RuntimeSettings& settings = RuntimeSettings::instance();
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::APPLIED), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::AXIS_OUTPUT_LIMIT, 120)));
        TEST_ASSERT_EQUAL_UINT16(120, settings.snapshot().axis_limit);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::INVALID_VALUE), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::AXIS_OUTPUT_LIMIT, 351)));
        TEST_ASSERT_EQUAL_UINT16(120, settings.snapshot().axis_limit);

        RuntimeSettingsRecord::Values values{};
        uint8_t after[MAX_RECORD_SIZE]{};
        size_t after_length = 0;
        TEST_ASSERT_TRUE(read_record(after, sizeof(after), &after_length));
        TEST_ASSERT_EQUAL_UINT(RuntimeSettingsRecord::FILE_SIZE, after_length);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettingsRecord::DecodeResult::VALID), static_cast<int>(RuntimeSettingsRecord::decode(after, after_length, values)));
        TEST_ASSERT_EQUAL_UINT16(120, values.axis_limit);
        TEST_ASSERT_FALSE(record_matches(before, before_length));
    }

    void test_tried_value_is_active_but_not_saved()
    {
        RuntimeSettings& settings = RuntimeSettings::instance();
        const float saved = settings.snapshot().isolation_power;
        const float tried = saved == 2.0f ? 3.0f : 2.0f;
        uint32_t raw = 0;
        memcpy(&raw, &tried, sizeof(raw));

        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::APPLIED), static_cast<int>(settings.tryParameter(RuntimeSettingsParameter::Key::ISOLATION_CURVE_POWER, raw)));
        TEST_ASSERT_EQUAL_FLOAT(tried, settings.active().isolation_power);
        TEST_ASSERT_EQUAL_FLOAT(saved, settings.snapshot().isolation_power);
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::UNKNOWN_KEY), static_cast<int>(settings.tryParameter(RuntimeSettingsParameter::Key::BRIGHTNESS, 1)));

        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettings::SetResult::APPLIED), static_cast<int>(settings.setParameter(RuntimeSettingsParameter::Key::BRIGHTNESS, LED_BRIGHTNESS)));
        TEST_ASSERT_EQUAL_FLOAT(saved, settings.active().isolation_power);
    }

    void test_restore_and_persist_runtime_defaults_at_suite_end()
    {
        TEST_ASSERT_TRUE(RuntimeSettings::instance().resetToDefaults());
        assert_defaults();

        uint8_t record[MAX_RECORD_SIZE]{};
        size_t length = 0;
        TEST_ASSERT_TRUE(read_record(record, sizeof(record), &length));
        TEST_ASSERT_EQUAL_UINT(RuntimeSettingsRecord::FILE_SIZE, length);
        RuntimeSettingsRecord::Values values{};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(RuntimeSettingsRecord::DecodeResult::VALID), static_cast<int>(RuntimeSettingsRecord::decode(record, length, values)));
        TEST_ASSERT_EQUAL_UINT32(RUNNING_STATE_INACTIVITY_TIMEOUT_MS, values.inactivity_timeout_ms);
        TEST_ASSERT_EQUAL_UINT16(AXIS_LIMIT, values.axis_limit);
    }
}

void setUp() {}
void tearDown() {}

void setup()
{
    Serial.begin(115200);
    delay(1000);
    Serial.println("RP2350 test runner connected");
    UNITY_BEGIN();
    RUN_TEST(test_unknown_version_uses_defaults_and_preserves_file);
    RUN_TEST(test_bad_checksum_uses_defaults_and_preserves_file);
    RUN_TEST(test_truncated_record_uses_defaults_and_preserves_file);
    RUN_TEST(test_invalid_boolean_uses_defaults_and_preserves_file);
    RUN_TEST(test_verified_temporary_record_is_recovered_when_primary_is_missing);
    RUN_TEST(test_parameter_set_is_persisted_synchronously);
    RUN_TEST(test_setting_default_repairs_invalid_record);
    RUN_TEST(test_rgb_set_persists_and_invalid_glow_range_is_atomic);
    RUN_TEST(test_translation_normalization_set_persists_and_invalid_value_is_atomic);
    RUN_TEST(test_motion_settings_set_persists_and_invalid_value_is_atomic);
    RUN_TEST(test_inactivity_timeout_set_persists_and_invalid_value_is_atomic);
    RUN_TEST(test_axis_limit_set_persists_and_invalid_value_is_atomic);
    RUN_TEST(test_tried_value_is_active_but_not_saved);
    RUN_TEST(test_restore_and_persist_runtime_defaults_at_suite_end);
    UNITY_END();
}

void loop() {}