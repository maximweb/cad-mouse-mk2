#include <unity.h>

#include "hid_axis_output.h"

namespace {
    void test_runtime_axis_limit_clamps_to_descriptor_range()
    {
        TEST_ASSERT_EQUAL_INT16(1, HIDAxisOutput::scale(1.0f, false, 1));
        TEST_ASSERT_EQUAL_INT16(-350, HIDAxisOutput::scale(-1.0f, false, 350));
        TEST_ASSERT_EQUAL_INT16(200, HIDAxisOutput::scale(2.0f, false, 200));
        TEST_ASSERT_EQUAL_INT16(-200, HIDAxisOutput::scale(2.0f, true, 200));
        TEST_ASSERT_EQUAL_INT16(0, HIDAxisOutput::scale(1.0f, false, 0));
    }
}

void setUp() {}
void tearDown() {}

int main()
{
    UNITY_BEGIN();
    RUN_TEST(test_runtime_axis_limit_clamps_to_descriptor_range);
    return UNITY_END();
}