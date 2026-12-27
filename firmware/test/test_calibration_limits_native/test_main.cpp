#include <unity.h>

#include "calibration_limits.h"

namespace {
    void test_value_clamped_to_a_bound_counts_as_at_limit()
    {
        TEST_ASSERT_TRUE(CalibrationLimits::atLimit(1.0f, -1.0f, 1.0f));
        TEST_ASSERT_TRUE(CalibrationLimits::atLimit(-1.0f, -1.0f, 1.0f));
        TEST_ASSERT_FALSE(CalibrationLimits::atLimit(0.999f, -1.0f, 1.0f));
        TEST_ASSERT_FALSE(CalibrationLimits::atLimit(0.0f, -1.0f, 1.0f));
    }

    void test_names_are_listed_or_none()
    {
        char names[64];
        CalibrationLimits::format(0, names, sizeof(names));
        TEST_ASSERT_EQUAL_STRING("none", names);
        CalibrationLimits::format((1u << 5) | (1u << 6), names, sizeof(names));
        TEST_ASSERT_EQUAL_STRING("rz,moment_1", names);
        CalibrationLimits::format(0x1FF, names, sizeof(names));
        TEST_ASSERT_EQUAL_STRING("x,y,z,rx,ry,rz,moment_1,moment_2,moment_3", names);
    }
}

void setUp() {}
void tearDown() {}

int main()
{
    UNITY_BEGIN();
    RUN_TEST(test_value_clamped_to_a_bound_counts_as_at_limit);
    RUN_TEST(test_names_are_listed_or_none);
    return UNITY_END();
}
