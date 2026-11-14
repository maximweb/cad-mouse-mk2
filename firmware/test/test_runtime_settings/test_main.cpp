#include <Arduino.h>
#include <LittleFS.h>
#include <string.h>
#include <unity.h>

#include "filesystem_manager.h"
#include "runtime_settings.h"
#include "runtime_settings_record.h"

namespace {
    constexpr char SETTINGS_PATH[] = "/runtime_settings.bin";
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
        TEST_ASSERT_EQUAL_UINT8(LED_BRIGHTNESS, settings.ledBrightness());
        TEST_ASSERT_EQUAL_UINT8(LED_USE_INPUT_GLOW_EFFECT ? 1 : 0, settings.inputGlowEnabled() ? 1 : 0);
        TEST_ASSERT_EQUAL_UINT8(LED_MASTER_ENABLED ? 1 : 0, settings.ledMasterEnabled() ? 1 : 0);
        TEST_ASSERT_EQUAL_UINT8(LED_STATUS_DIM_BRIGHTNESS, settings.ledStatusDimBrightness());
        TEST_ASSERT_EQUAL_HEX32(LED_RUNNING_COLOR, settings.ledRunningColor());
        TEST_ASSERT_EQUAL_HEX32(LED_RUNNING_WITHOUT_CALIBRATION_COLOR, settings.ledRunningWithoutCalibrationColor());
        TEST_ASSERT_EQUAL_HEX32(LED_INPUT_GLOW_COLOR, settings.ledInputGlowColor());
        TEST_ASSERT_EQUAL_UINT8(LED_INPUT_GLOW_MIN_BRIGHTNESS, settings.ledInputGlowMinBrightness());
        TEST_ASSERT_EQUAL_UINT8(LED_INPUT_GLOW_MAX_BRIGHTNESS, settings.ledInputGlowMaxBrightness());
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_X_MAX, settings.snapshot().normalization_x_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_X_MIN, settings.snapshot().normalization_x_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_Y_MAX, settings.snapshot().normalization_y_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_Y_MIN, settings.snapshot().normalization_y_min);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_Z_MAX, settings.snapshot().normalization_z_max);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, NORMALIZATION_Z_MIN, settings.snapshot().normalization_z_min);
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
    RUN_TEST(test_parameter_set_is_persisted_synchronously);
    RUN_TEST(test_setting_default_repairs_invalid_record);
    RUN_TEST(test_rgb_set_persists_and_invalid_glow_range_is_atomic);
    RUN_TEST(test_translation_normalization_set_persists_and_invalid_value_is_atomic);
    UNITY_END();
}

void loop() {}