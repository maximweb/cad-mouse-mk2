#include <unity.h>

#include "capture_mode_flag.h"
#include "hid_capture_frame.h"
#include "hid_capture_ring.h"

namespace {
    void test_frame_counter_keeps_the_flag_bits_and_wraps_at_32()
    {
        HidCaptureFrame frame{};
        frame.flags = HidCaptureFrame::FLAG_DT_FALLBACK | HidCaptureFrame::FLAG_OVERFLOW;

        frame.setCounter(33);

        TEST_ASSERT_EQUAL_HEX8(0x0D, frame.flags);
    }

    void test_frame_packs_little_endian_fields_in_63_bytes()
    {
        HidCaptureFrame frame{};
        frame.seq = 0x01020304u;
        frame.timestamp_us = 0x0A0B0C0Du;
        frame.flags = 0x05;
        frame.raw[0] = -2;
        frame.raw[8] = 32767;
        frame.pose[0] = 1.0f;
        frame.output[0] = 32767;
        frame.output[5] = -32767;

        uint8_t bytes[HidCaptureFrame::SIZE] = {0};
        frame.pack(bytes);

        TEST_ASSERT_EQUAL_UINT(63, HidCaptureFrame::SIZE);
        TEST_ASSERT_EQUAL_HEX8(0x04, bytes[0]);
        TEST_ASSERT_EQUAL_HEX8(0x01, bytes[3]);
        TEST_ASSERT_EQUAL_HEX8(0x0D, bytes[4]);
        TEST_ASSERT_EQUAL_HEX8(0x05, bytes[8]);
        TEST_ASSERT_EQUAL_HEX8(0xFE, bytes[9]);
        TEST_ASSERT_EQUAL_HEX8(0xFF, bytes[10]);
        TEST_ASSERT_EQUAL_HEX8(0xFF, bytes[25]);
        TEST_ASSERT_EQUAL_HEX8(0x7F, bytes[26]);
        // 1.0f as IEEE-754 bits 0x3F800000, little-endian at the start of the pose block.
        TEST_ASSERT_EQUAL_HEX8(0x00, bytes[27]);
        TEST_ASSERT_EQUAL_HEX8(0x00, bytes[28]);
        TEST_ASSERT_EQUAL_HEX8(0x80, bytes[29]);
        TEST_ASSERT_EQUAL_HEX8(0x3F, bytes[30]);
        TEST_ASSERT_EQUAL_HEX8(0xFF, bytes[51]);
        TEST_ASSERT_EQUAL_HEX8(0x7F, bytes[52]);
        TEST_ASSERT_EQUAL_HEX8(0x01, bytes[61]);
        TEST_ASSERT_EQUAL_HEX8(0x80, bytes[62]);
    }

    void test_quantizers_round_and_clamp()
    {
        TEST_ASSERT_EQUAL_INT16(8, HidCaptureFrame::quantizeRawCounts(1.0f));
        TEST_ASSERT_EQUAL_INT16(-8, HidCaptureFrame::quantizeRawCounts(-1.0f));
        TEST_ASSERT_EQUAL_INT16(32767, HidCaptureFrame::quantizeRawCounts(10000.0f));

        TEST_ASSERT_EQUAL_INT16(32767, HidCaptureFrame::quantizeNormalized(1.5f));
        TEST_ASSERT_EQUAL_INT16(-32767, HidCaptureFrame::quantizeNormalized(-2.0f));
        TEST_ASSERT_EQUAL_INT16(8192, HidCaptureFrame::quantizeNormalized(0.25f));
    }

    void test_ring_is_fifo_and_rejects_pushes_when_full()
    {
        SpscFrameRing<2, 3> ring;
        const uint8_t a[3] = {1, 2, 3};
        const uint8_t b[3] = {4, 5, 6};
        const uint8_t c[3] = {7, 8, 9};
        uint8_t out[3] = {0};

        TEST_ASSERT_FALSE(ring.front(out));
        TEST_ASSERT_TRUE(ring.push(a));
        TEST_ASSERT_TRUE(ring.push(b));
        TEST_ASSERT_FALSE(ring.push(c));

        TEST_ASSERT_TRUE(ring.front(out));
        TEST_ASSERT_EQUAL_UINT8_ARRAY(a, out, 3);
        ring.pop();
        TEST_ASSERT_TRUE(ring.push(c));

        TEST_ASSERT_TRUE(ring.front(out));
        TEST_ASSERT_EQUAL_UINT8_ARRAY(b, out, 3);
        ring.pop();
        TEST_ASSERT_TRUE(ring.front(out));
        TEST_ASSERT_EQUAL_UINT8_ARRAY(c, out, 3);
        ring.pop();
        TEST_ASSERT_FALSE(ring.front(out));
    }

    void test_capture_request_needs_magic_and_its_complement()
    {
        const CaptureModeFlag::Words words = CaptureModeFlag::encode();
        TEST_ASSERT_TRUE(CaptureModeFlag::isRequested(words.first, words.second));
        TEST_ASSERT_FALSE(CaptureModeFlag::isRequested(0u, 0u));
        TEST_ASSERT_FALSE(CaptureModeFlag::isRequested(words.first, words.first));
        TEST_ASSERT_FALSE(CaptureModeFlag::isRequested(words.second, words.first));
    }
}

void setUp() {}
void tearDown() {}

int main()
{
    UNITY_BEGIN();
    RUN_TEST(test_frame_packs_little_endian_fields_in_63_bytes);
    RUN_TEST(test_frame_counter_keeps_the_flag_bits_and_wraps_at_32);
    RUN_TEST(test_quantizers_round_and_clamp);
    RUN_TEST(test_ring_is_fifo_and_rejects_pushes_when_full);
    RUN_TEST(test_capture_request_needs_magic_and_its_complement);
    return UNITY_END();
}
