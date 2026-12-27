#include <unity.h>

#include "normalization_math.h"
#include "translation_normalization.h"

namespace {
    void test_runtime_translation_limits_control_both_directions()
    {
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, 1.0f, TranslationNormalization::scale(2.0f, 2.0f, 2.0f, 4.0f));
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, -0.25f, TranslationNormalization::scale(-0.5f, 2.0f, 2.0f, 4.0f));
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, -1.0f, TranslationNormalization::scale(-4.0f, -4.0f, 2.0f, 4.0f));
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, 0.125f, TranslationNormalization::scale(0.5f, -4.0f, 2.0f, 4.0f));
    }

    void test_runtime_rotation_limits_control_positive_and_negative_scaling()
    {
        TEST_ASSERT_FLOAT_WITHIN(0.001f, 0.1f / (20.0f * 3.14159265f / 180.0f), NormalizationMath::scaleRotation(0.1f, 20.0f, 10.0f));
        TEST_ASSERT_FLOAT_WITHIN(0.001f, -0.1f / (10.0f * 3.14159265f / 180.0f), NormalizationMath::scaleRotation(-0.1f, 20.0f, 10.0f));
    }

    void test_runtime_deadzone_and_isolation_power()
    {
        float position[3] = {0.05f, 0.0f, 0.0f};
        float velocity[3] = {0.1f, 0.0f, 0.0f};
        NormalizationMath::apply3dDeadzoneCoupled(position, velocity, 0.1f, 1.0f);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, 0.0f, position[0]);
        TEST_ASSERT_FLOAT_WITHIN(0.0001f, 0.0f, velocity[0]);

        position[0] = 0.5f;
        velocity[0] = 0.5f;
        NormalizationMath::apply3dDeadzoneCoupled(position, velocity, 0.1f, 1.0f);
        TEST_ASSERT_FLOAT_WITHIN(0.001f, 0.444444f, position[0]);
        TEST_ASSERT_FLOAT_WITHIN(0.001f, 0.444444f, velocity[0]);
        TEST_ASSERT_FLOAT_WITHIN(0.001f, 0.25f, NormalizationMath::applyPower(0.5f, 2.0f));
        for (int halves = 1; halves <= 10; ++halves) {
            const float power = 0.5f * static_cast<float>(halves);
            TEST_ASSERT_FLOAT_WITHIN(0.0001f, powf(0.7f, power), NormalizationMath::applyPower(0.7f, power));
        }
    }
}

void setUp() {}
void tearDown() {}

int main()
{
    UNITY_BEGIN();
    RUN_TEST(test_runtime_translation_limits_control_both_directions);
    RUN_TEST(test_runtime_rotation_limits_control_positive_and_negative_scaling);
    RUN_TEST(test_runtime_deadzone_and_isolation_power);
    return UNITY_END();
}