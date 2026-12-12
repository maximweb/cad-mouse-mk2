#include <unity.h>

#include "led_input_glow_mixer.h"

namespace {
    using LEDInputGlowMixer::Motion;
    using LEDInputGlowMixer::PixelOutput;
    using LEDInputGlowMixer::Settings;

    Settings make_settings(bool use_axis_colors)
    {
        Settings settings{};
        settings.use_axis_colors = use_axis_colors;
        settings.running_color = 0x000000;
        settings.single_glow_color = 0xFFFFFF;
        settings.base_brightness = 40;
        settings.min_brightness = 10;
        settings.max_brightness = 200;
        return settings;
    }

    bool contains_color(const PixelOutput (&output)[LEDInputGlowMixer::PIXEL_COUNT], uint32_t color)
    {
        for (uint8_t i = 0; i < LEDInputGlowMixer::PIXEL_COUNT; ++i) {
            if (output[i].color == color) {
                return true;
            }
        }
        return false;
    }

    void test_single_color_mode_preserves_motion_interpolation_and_brightness()
    {
        Settings settings = make_settings(false);
        PixelOutput output[LEDInputGlowMixer::PIXEL_COUNT]{};

        LEDInputGlowMixer::render(Motion{0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f}, settings, output);
        for (uint8_t i = 0; i < LEDInputGlowMixer::PIXEL_COUNT; ++i) {
            TEST_ASSERT_EQUAL_HEX32(settings.running_color, output[i].color);
            TEST_ASSERT_EQUAL_UINT8(settings.base_brightness, output[i].brightness);
        }

        LEDInputGlowMixer::render(Motion{0.5f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f}, settings, output);
        TEST_ASSERT_EQUAL_HEX32(0x808080, output[5].color);
        TEST_ASSERT_EQUAL_HEX32(0x808080, output[6].color);
        TEST_ASSERT_EQUAL_UINT8(120, output[5].brightness);
        TEST_ASSERT_EQUAL_UINT8(120, output[6].brightness);

        LEDInputGlowMixer::render(Motion{0.0f, 0.0f, 0.5f, 0.0f, 0.0f, 0.0f}, settings, output);
        for (uint8_t i = 0; i < LEDInputGlowMixer::PIXEL_COUNT; ++i) {
            TEST_ASSERT_EQUAL_HEX32(0x808080, output[i].color);
            TEST_ASSERT_EQUAL_UINT8(60, output[i].brightness);
        }
    }

    void test_each_signed_axis_selects_its_own_color()
    {
        Settings settings = make_settings(true);
        for (uint8_t i = 0; i < LEDInputGlowMixer::AXIS_COLOR_COUNT; ++i) {
            settings.axis_colors[i] = static_cast<uint32_t>(i + 1) * 0x10101;
        }

        for (uint8_t i = 0; i < LEDInputGlowMixer::AXIS_COLOR_COUNT; ++i) {
            Motion motion{};
            const float sign = i % 2 == 0 ? 1.0f : -1.0f;
            switch (i / 2) {
                case 0:
                    motion.x = sign;
                    break;
                case 1:
                    motion.y = sign;
                    break;
                case 2:
                    motion.z = sign;
                    break;
                case 3:
                    motion.rx = sign;
                    break;
                case 4:
                    motion.ry = sign;
                    break;
                case 5:
                    motion.rz = sign;
                    break;
            }

            PixelOutput output[LEDInputGlowMixer::PIXEL_COUNT]{};
            LEDInputGlowMixer::render(motion, settings, output);
            TEST_ASSERT_TRUE(contains_color(output, settings.axis_colors[i]));
        }
    }

    void test_diagonal_motion_blends_contributing_axis_colors()
    {
        Settings settings = make_settings(true);
        settings.axis_colors[0] = 0xFF0000;
        settings.axis_colors[2] = 0x0000FF;
        PixelOutput output[LEDInputGlowMixer::PIXEL_COUNT]{};

        LEDInputGlowMixer::render(Motion{1.0f, 1.0f, 0.0f, 0.0f, 0.0f, 0.0f}, settings, output);

        TEST_ASSERT_EQUAL_HEX32(0x800080, output[6].color);
        TEST_ASSERT_EQUAL_HEX32(0x800080, output[7].color);
        TEST_ASSERT_EQUAL_UINT8(settings.max_brightness, output[6].brightness);
        TEST_ASSERT_EQUAL_UINT8(settings.max_brightness, output[7].brightness);
    }

    void test_z_colors_cover_ring_and_preserve_signed_brightness_response()
    {
        Settings settings = make_settings(true);
        settings.axis_colors[4] = 0x12AB34;
        settings.axis_colors[5] = 0x56789A;
        PixelOutput output[LEDInputGlowMixer::PIXEL_COUNT]{};

        LEDInputGlowMixer::render(Motion{0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 0.0f}, settings, output);
        for (uint8_t i = 0; i < LEDInputGlowMixer::PIXEL_COUNT; ++i) {
            TEST_ASSERT_EQUAL_HEX32(settings.axis_colors[4], output[i].color);
            TEST_ASSERT_EQUAL_UINT8(80, output[i].brightness);
        }

        LEDInputGlowMixer::render(Motion{0.0f, 0.0f, -1.0f, 0.0f, 0.0f, 0.0f}, settings, output);
        for (uint8_t i = 0; i < LEDInputGlowMixer::PIXEL_COUNT; ++i) {
            TEST_ASSERT_EQUAL_HEX32(settings.axis_colors[5], output[i].color);
            TEST_ASSERT_EQUAL_UINT8(settings.min_brightness, output[i].brightness);
        }
    }

    void test_rz_colors_follow_the_existing_signed_arc()
    {
        Settings settings = make_settings(true);
        settings.axis_colors[10] = 0xAA1100;
        settings.axis_colors[11] = 0x0011AA;
        PixelOutput output[LEDInputGlowMixer::PIXEL_COUNT]{};

        LEDInputGlowMixer::render(Motion{0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f}, settings, output);
        for (uint8_t i = 0; i < LEDInputGlowMixer::PIXEL_COUNT; ++i) {
            const uint32_t expected = i >= 4 ? settings.axis_colors[10] : settings.running_color;
            TEST_ASSERT_EQUAL_HEX32(expected, output[i].color);
        }

        LEDInputGlowMixer::render(Motion{0.0f, 0.0f, 0.0f, 0.0f, 0.0f, -1.0f}, settings, output);
        for (uint8_t i = 0; i < LEDInputGlowMixer::PIXEL_COUNT; ++i) {
            const uint32_t expected = i < 4 ? settings.axis_colors[11] : settings.running_color;
            TEST_ASSERT_EQUAL_HEX32(expected, output[i].color);
        }

        settings.use_axis_colors = false;
        LEDInputGlowMixer::render(Motion{0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.375f}, settings, output);
        TEST_ASSERT_EQUAL_HEX32(settings.single_glow_color, output[4].color);
        TEST_ASSERT_EQUAL_HEX32(0x808080, output[5].color);
        TEST_ASSERT_EQUAL_HEX32(settings.running_color, output[6].color);
        TEST_ASSERT_EQUAL_UINT8(settings.max_brightness, output[4].brightness);
        TEST_ASSERT_EQUAL_UINT8(120, output[5].brightness);
        TEST_ASSERT_EQUAL_UINT8(settings.base_brightness, output[6].brightness);
    }

    void test_axis_palette_does_not_change_brightness_and_cancelling_axes_stay_neutral()
    {
        Settings single_settings = make_settings(false);
        Settings axis_settings = make_settings(true);
        for (uint8_t i = 0; i < LEDInputGlowMixer::AXIS_COLOR_COUNT; ++i) {
            axis_settings.axis_colors[i] = static_cast<uint32_t>(i + 1) * 0x10101;
        }
        const Motion motion{0.7f, 0.2f, -0.3f, 0.1f, 0.3f, 0.6f};
        PixelOutput single_output[LEDInputGlowMixer::PIXEL_COUNT]{};
        PixelOutput axis_output[LEDInputGlowMixer::PIXEL_COUNT]{};
        LEDInputGlowMixer::render(motion, single_settings, single_output);
        LEDInputGlowMixer::render(motion, axis_settings, axis_output);
        for (uint8_t i = 0; i < LEDInputGlowMixer::PIXEL_COUNT; ++i) {
            TEST_ASSERT_EQUAL_UINT8(single_output[i].brightness, axis_output[i].brightness);
        }

        const Motion cancelled_x{1.0f, 0.0f, 0.0f, 0.0f, -1.0f, 0.0f};
        LEDInputGlowMixer::render(cancelled_x, axis_settings, axis_output);
        for (uint8_t i = 0; i < LEDInputGlowMixer::PIXEL_COUNT; ++i) {
            TEST_ASSERT_EQUAL_HEX32(axis_settings.running_color, axis_output[i].color);
            TEST_ASSERT_EQUAL_UINT8(axis_settings.base_brightness, axis_output[i].brightness);
        }

        const Motion cancelled_y{0.0f, 1.0f, 0.0f, 1.0f, 0.0f, 0.0f};
        LEDInputGlowMixer::render(cancelled_y, axis_settings, axis_output);
        for (uint8_t i = 0; i < LEDInputGlowMixer::PIXEL_COUNT; ++i) {
            TEST_ASSERT_EQUAL_HEX32(axis_settings.running_color, axis_output[i].color);
            TEST_ASSERT_EQUAL_UINT8(axis_settings.base_brightness, axis_output[i].brightness);
        }
    }
}

int main()
{
    UNITY_BEGIN();
    RUN_TEST(test_single_color_mode_preserves_motion_interpolation_and_brightness);
    RUN_TEST(test_each_signed_axis_selects_its_own_color);
    RUN_TEST(test_diagonal_motion_blends_contributing_axis_colors);
    RUN_TEST(test_z_colors_cover_ring_and_preserve_signed_brightness_response);
    RUN_TEST(test_rz_colors_follow_the_existing_signed_arc);
    RUN_TEST(test_axis_palette_does_not_change_brightness_and_cancelling_axes_stay_neutral);
    return UNITY_END();
}
