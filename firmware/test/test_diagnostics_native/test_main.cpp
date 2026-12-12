#include <unity.h>

#include "diagnostic_snapshot.h"

namespace {
    void test_sensor_snapshot_preserves_last_good_sample_on_failure()
    {
        DiagnosticSnapshot diagnostics;
        const float initial[9] = {1, 2, 3, 4, 5, 6, 7, 8, 9};
        const float failed[9] = {};
        TEST_ASSERT_FALSE(diagnostics.sensors().has_read);
        TEST_ASSERT_FALSE(diagnostics.sensors().has_sample);

        diagnostics.recordSensorRead(failed, 2, 10);
        TEST_ASSERT_TRUE(diagnostics.sensors().has_read);
        TEST_ASSERT_FALSE(diagnostics.sensors().has_sample);
        TEST_ASSERT_EQUAL_UINT8(2, diagnostics.sensors().status);

        diagnostics.recordSensorRead(initial, 0, 20);
        diagnostics.recordSensorRead(failed, 4, 30);
        const DiagnosticSnapshot::Sensors& sensors = diagnostics.sensors();
        TEST_ASSERT_TRUE(sensors.has_sample);
        TEST_ASSERT_EQUAL_UINT32(20, sensors.sample_time_ms);
        TEST_ASSERT_EQUAL_UINT32(30, sensors.read_time_ms);
        TEST_ASSERT_EQUAL_UINT8(4, sensors.status);
        TEST_ASSERT_EQUAL_FLOAT_ARRAY(initial, sensors.values, 9);
    }

    void test_filtered_snapshot_copies_six_axes_and_updates_timestamp()
    {
        DiagnosticSnapshot diagnostics;
        const float filtered[12] = {0.1f, 0.2f, 0.3f, -0.4f, -0.5f, -0.6f, 7, 8, 9, 10, 11, 12};
        TEST_ASSERT_FALSE(diagnostics.filtered().valid);
        diagnostics.recordFiltered(filtered, 123);
        TEST_ASSERT_TRUE(diagnostics.filtered().valid);
        TEST_ASSERT_EQUAL_UINT32(123, diagnostics.filtered().sample_time_ms);
        TEST_ASSERT_EQUAL_FLOAT_ARRAY(filtered, diagnostics.filtered().values, 6);
    }
}

void setUp() {}
void tearDown() {}

int main()
{
    UNITY_BEGIN();
    RUN_TEST(test_sensor_snapshot_preserves_last_good_sample_on_failure);
    RUN_TEST(test_filtered_snapshot_copies_six_axes_and_updates_timestamp);
    return UNITY_END();
}
