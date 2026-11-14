#include <unity.h>

#include "hid_led_master_report.h"
#include "led_master_policy.h"

namespace {
    void test_report_parser_accepts_only_boolean_output()
    {
        uint8_t enabled = 9;
        const uint8_t on[] = {1};
        const uint8_t off[] = {0};
        TEST_ASSERT_TRUE(HIDLedMasterReport::parse(0x04, true, on, sizeof(on), enabled));
        TEST_ASSERT_EQUAL_UINT8(1, enabled);
        TEST_ASSERT_TRUE(HIDLedMasterReport::parse(0x04, true, off, sizeof(off), enabled));
        TEST_ASSERT_EQUAL_UINT8(0, enabled);
    }

    void test_report_parser_rejects_malformed_reports_without_mutation()
    {
        uint8_t enabled = 1;
        const uint8_t valid[] = {0};
        const uint8_t invalid_value[] = {2};
        const uint8_t extra_byte[] = {0, 1};

        TEST_ASSERT_FALSE(HIDLedMasterReport::parse(0x03, true, valid, sizeof(valid), enabled));
        TEST_ASSERT_FALSE(HIDLedMasterReport::parse(0x04, false, valid, sizeof(valid), enabled));
        TEST_ASSERT_FALSE(HIDLedMasterReport::parse(0x04, true, nullptr, sizeof(valid), enabled));
        TEST_ASSERT_FALSE(HIDLedMasterReport::parse(0x04, true, valid, 0, enabled));
        TEST_ASSERT_FALSE(HIDLedMasterReport::parse(0x04, true, extra_byte, sizeof(extra_byte), enabled));
        TEST_ASSERT_FALSE(HIDLedMasterReport::parse(0x04, true, invalid_value, sizeof(invalid_value), enabled));
        TEST_ASSERT_EQUAL_UINT8(1, enabled);
    }

    void test_master_enabled_uses_normal_brightness()
    {
        TEST_ASSERT_EQUAL_UINT8(40, LedMasterPolicy::brightness(true, 40, 8, false, false));
        TEST_ASSERT_EQUAL_UINT8(40, LedMasterPolicy::brightness(true, 40, 8, true, false));
        TEST_ASSERT_FALSE(LedMasterPolicy::suppressRunning(true, false, true));
    }

    void test_master_disabled_dims_status_and_suppresses_running()
    {
        TEST_ASSERT_EQUAL_UINT8(8, LedMasterPolicy::brightness(false, 40, 8, false, false));
        TEST_ASSERT_EQUAL_UINT8(0, LedMasterPolicy::brightness(false, 40, 8, true, false));
        TEST_ASSERT_TRUE(LedMasterPolicy::suppressRunning(false, false, true));
        TEST_ASSERT_FALSE(LedMasterPolicy::suppressRunning(false, false, false));
    }

    void test_master_disabled_keeps_temporary_animation_dimmed()
    {
        TEST_ASSERT_EQUAL_UINT8(8, LedMasterPolicy::brightness(false, 40, 8, true, true));
        TEST_ASSERT_FALSE(LedMasterPolicy::suppressRunning(false, true, true));
    }
}

int main()
{
    UNITY_BEGIN();
    RUN_TEST(test_report_parser_accepts_only_boolean_output);
    RUN_TEST(test_report_parser_rejects_malformed_reports_without_mutation);
    RUN_TEST(test_master_enabled_uses_normal_brightness);
    RUN_TEST(test_master_disabled_dims_status_and_suppresses_running);
    RUN_TEST(test_master_disabled_keeps_temporary_animation_dimmed);
    return UNITY_END();
}
