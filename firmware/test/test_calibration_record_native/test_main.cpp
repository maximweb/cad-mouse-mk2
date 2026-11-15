#include <unity.h>

#include "calibration_record.h"

namespace {
    constexpr CalibrationRecord::Values TEST_VALUES{{0.18f, 0.19f, 0.20f}, {0.1f, -0.2f, 0.3f, -0.4f, 0.5f, -0.6f}};

    void test_calibration_record_roundtrip()
    {
        uint8_t record[CalibrationRecord::FILE_SIZE]{};
        TEST_ASSERT_TRUE(CalibrationRecord::encode(TEST_VALUES, record, sizeof(record)));

        CalibrationRecord::Values actual{};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(CalibrationRecord::DecodeResult::VALID), static_cast<int>(CalibrationRecord::decode(record, sizeof(record), actual)));
        for (uint8_t index = 0; index < 3; ++index) {
            TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.magnetic_moments[index], actual.magnetic_moments[index]);
        }
        for (uint8_t index = 0; index < 6; ++index) {
            TEST_ASSERT_FLOAT_WITHIN(0.0001f, TEST_VALUES.offsets[index], actual.offsets[index]);
        }
    }

    void test_calibration_record_rejects_bad_version_checksum_and_nan()
    {
        uint8_t record[CalibrationRecord::FILE_SIZE]{};
        TEST_ASSERT_TRUE(CalibrationRecord::encode(TEST_VALUES, record, sizeof(record)));
        record[3] = static_cast<uint8_t>(CalibrationRecord::VERSION + 1);
        record[sizeof(record) - 1] = CalibrationRecord::checksum(record, sizeof(record) - 1);
        CalibrationRecord::Values output{};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(CalibrationRecord::DecodeResult::UNSUPPORTED_VERSION), static_cast<int>(CalibrationRecord::decode(record, sizeof(record), output)));

        TEST_ASSERT_TRUE(CalibrationRecord::encode(TEST_VALUES, record, sizeof(record)));
        record[sizeof(record) - 1] ^= 0x01;
        TEST_ASSERT_EQUAL_INT(static_cast<int>(CalibrationRecord::DecodeResult::INVALID_CHECKSUM), static_cast<int>(CalibrationRecord::decode(record, sizeof(record), output)));

        CalibrationRecord::Values invalid = TEST_VALUES;
        invalid.offsets[0] = NAN;
        TEST_ASSERT_FALSE(CalibrationRecord::encode(invalid, record, sizeof(record)));

        uint8_t legacy_record[36]{};
        TEST_ASSERT_EQUAL_INT(static_cast<int>(CalibrationRecord::DecodeResult::INVALID_SIZE), static_cast<int>(CalibrationRecord::decode(legacy_record, sizeof(legacy_record), output)));
    }
}

void setUp() {}
void tearDown() {}

int main()
{
    UNITY_BEGIN();
    RUN_TEST(test_calibration_record_roundtrip);
    RUN_TEST(test_calibration_record_rejects_bad_version_checksum_and_nan);
    return UNITY_END();
}