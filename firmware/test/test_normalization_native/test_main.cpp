#include <unity.h>

#include "translation_normalization.h"

namespace {
    void test_runtime_translation_limits_control_both_directions()
    {
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, 1.0f, TranslationNormalization::scale(2.0f, 2.0f, 2.0f, 4.0f));
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, -0.25f, TranslationNormalization::scale(-0.5f, 2.0f, 2.0f, 4.0f));
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, -1.0f, TranslationNormalization::scale(-4.0f, -4.0f, 2.0f, 4.0f));
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, 0.125f, TranslationNormalization::scale(0.5f, -4.0f, 2.0f, 4.0f));
    }
}

void setUp() {}
void tearDown() {}

int main()
{
    UNITY_BEGIN();
    RUN_TEST(test_runtime_translation_limits_control_both_directions);
    return UNITY_END();
}