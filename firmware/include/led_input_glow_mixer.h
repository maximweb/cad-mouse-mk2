#pragma once

#include <math.h>
#include <stdint.h>

namespace LEDInputGlowMixer {
    constexpr uint8_t PIXEL_COUNT = 8;
    constexpr uint8_t AXIS_COLOR_COUNT = 12;

    struct Motion {
        float x;
        float y;
        float z;
        float rx;
        float ry;
        float rz;
    };

    struct Settings {
        bool use_axis_colors;
        uint32_t running_color;
        uint32_t single_glow_color;
        uint32_t axis_colors[AXIS_COLOR_COUNT];
        uint8_t base_brightness;
        uint8_t min_brightness;
        uint8_t max_brightness;
    };

    struct PixelOutput {
        uint32_t color;
        uint8_t brightness;
    };

    namespace Detail {
        constexpr float LED_DIRECTION_X[PIXEL_COUNT] = {
          -0.38268343f, -0.92387953f, -0.92387953f, -0.38268343f,
          0.38268343f, 0.92387953f, 0.92387953f, 0.38268343f,
        };
        constexpr float LED_DIRECTION_Y[PIXEL_COUNT] = {
          0.92387953f, 0.38268343f, -0.38268343f, -0.92387953f,
          -0.92387953f, -0.38268343f, 0.38268343f, 0.92387953f,
        };
        constexpr uint8_t RZ_CW_PIXELS[4] = {3, 2, 1, 0};
        constexpr uint8_t RZ_CCW_PIXELS[4] = {4, 5, 6, 7};

        inline float clamp_unit(float value)
        {
            if (value < 0.0f) {
                return 0.0f;
            }
            if (value > 1.0f) {
                return 1.0f;
            }
            return value;
        }

        inline float clamp_signed_unit(float value)
        {
            if (value < -1.0f) {
                return -1.0f;
            }
            if (value > 1.0f) {
                return 1.0f;
            }
            return value;
        }

        inline uint8_t lerp_channel(uint8_t from, uint8_t to, float amount)
        {
            return static_cast<uint8_t>(from + (to - from) * amount + 0.5f);
        }

        inline uint8_t red(uint32_t color)
        {
            return static_cast<uint8_t>(color >> 16);
        }

        inline uint8_t green(uint32_t color)
        {
            return static_cast<uint8_t>(color >> 8);
        }

        inline uint8_t blue(uint32_t color)
        {
            return static_cast<uint8_t>(color);
        }

        inline uint32_t pack_rgb(uint8_t r, uint8_t g, uint8_t b)
        {
            return static_cast<uint32_t>(r) << 16 | static_cast<uint32_t>(g) << 8 | b;
        }

        inline uint32_t lerp_rgb(uint32_t from, uint32_t to, float amount)
        {
            return pack_rgb(
              lerp_channel(red(from), red(to), amount),
              lerp_channel(green(from), green(to), amount),
              lerp_channel(blue(from), blue(to), amount));
        }

        inline uint8_t signed_axis_color_index(uint8_t axis, float value)
        {
            return static_cast<uint8_t>(axis * 2 + (value < 0.0f ? 1 : 0));
        }

        inline uint32_t weighted_axis_color(const float* weights, const Settings& settings)
        {
            float total_weight = 0.0f;
            float red_sum = 0.0f;
            float green_sum = 0.0f;
            float blue_sum = 0.0f;
            for (uint8_t i = 0; i < AXIS_COLOR_COUNT; ++i) {
                const float weight = weights[i];
                total_weight += weight;
                red_sum += red(settings.axis_colors[i]) * weight;
                green_sum += green(settings.axis_colors[i]) * weight;
                blue_sum += blue(settings.axis_colors[i]) * weight;
            }

            if (total_weight <= 0.0f) {
                return settings.running_color;
            }
            return pack_rgb(
              static_cast<uint8_t>(red_sum / total_weight + 0.5f),
              static_cast<uint8_t>(green_sum / total_weight + 0.5f),
              static_cast<uint8_t>(blue_sum / total_weight + 0.5f));
        }
    }

    /**
     * @brief Calculate per-pixel Glow colors and brightness without hardware access.
     * @param motion Normalized pose values in the range [-1, 1].
     * @param settings Current running, palette, and shared brightness settings.
     * @param output Receives one packed RGB color and brightness per ring pixel.
     * @note Planar geometry retains the existing X/RY and Y/-RX mappings.
     */
    inline void render(const Motion& motion, const Settings& settings, PixelOutput (&output)[PIXEL_COUNT])
    {
        const float combined_x = motion.x + motion.ry;
        const float combined_y = motion.y - motion.rx;
        const float magnitude = Detail::clamp_unit(sqrtf(combined_x * combined_x + combined_y * combined_y));

        float direction_x = 0.0f;
        float direction_y = 0.0f;
        float strongest_projection = 1.0f;
        if (magnitude > 0.0f) {
            direction_x = combined_x / magnitude;
            direction_y = combined_y / magnitude;
            strongest_projection = 0.0f;
            for (uint8_t i = 0; i < PIXEL_COUNT; ++i) {
                const float projection = direction_x * Detail::LED_DIRECTION_X[i] + direction_y * Detail::LED_DIRECTION_Y[i];
                if (projection > strongest_projection) {
                    strongest_projection = projection;
                }
            }
        }

        const float planar_source_total = fabsf(motion.x) + fabsf(motion.y) + fabsf(motion.rx) + fabsf(motion.ry);
        const float z_activity = Detail::clamp_unit(fabsf(motion.z));
        const float rz_fill = Detail::clamp_unit(fabsf(motion.rz)) * 4.0f;
        const bool rz_clockwise = motion.rz < 0.0f;
        const uint8_t* rz_pixels = rz_clockwise ? Detail::RZ_CW_PIXELS : Detail::RZ_CCW_PIXELS;

        const float min_brightness_scale = settings.base_brightness == 0
          ? 0.0f
          : static_cast<float>(settings.min_brightness) / settings.base_brightness;
        const float z_brightness_scale = motion.z < 0.0f
          ? 1.0f + Detail::clamp_signed_unit(motion.z) * (1.0f - min_brightness_scale)
          : 1.0f + Detail::clamp_signed_unit(motion.z);

        for (uint8_t pixel = 0; pixel < PIXEL_COUNT; ++pixel) {
            float planar_influence = 0.0f;
            if (magnitude > 0.0f) {
                const float projection = direction_x * Detail::LED_DIRECTION_X[pixel] + direction_y * Detail::LED_DIRECTION_Y[pixel];
                planar_influence = Detail::clamp_unit(magnitude * projection / strongest_projection);
            }

            float rz_influence = 0.0f;
            for (uint8_t index = 0; index < 4; ++index) {
                if (rz_pixels[index] == pixel) {
                    rz_influence = Detail::clamp_unit(rz_fill - index);
                    break;
                }
            }

            const float influence = planar_influence > rz_influence ? planar_influence : rz_influence;
            const float color_influence = influence > z_activity ? influence : z_activity;
            uint32_t target_color = settings.single_glow_color;
            if (settings.use_axis_colors) {
                float color_weights[AXIS_COLOR_COUNT]{};
                if (planar_source_total > 0.0f) {
                    const float planar_scale = planar_influence / planar_source_total;
                    color_weights[Detail::signed_axis_color_index(0, motion.x)] += fabsf(motion.x) * planar_scale;
                    color_weights[Detail::signed_axis_color_index(1, motion.y)] += fabsf(motion.y) * planar_scale;
                    color_weights[Detail::signed_axis_color_index(3, motion.rx)] += fabsf(motion.rx) * planar_scale;
                    color_weights[Detail::signed_axis_color_index(4, motion.ry)] += fabsf(motion.ry) * planar_scale;
                }
                if (z_activity > 0.0f) {
                    color_weights[Detail::signed_axis_color_index(2, motion.z)] += z_activity;
                }
                if (rz_influence > 0.0f) {
                    color_weights[Detail::signed_axis_color_index(5, motion.rz)] += rz_influence;
                }
                target_color = Detail::weighted_axis_color(color_weights, settings);
            }
            output[pixel].color = Detail::lerp_rgb(settings.running_color, target_color, color_influence);

            uint8_t brightness = Detail::lerp_channel(settings.base_brightness, settings.max_brightness, influence);
            const float z_scaled_brightness = brightness * z_brightness_scale;
            if (z_scaled_brightness > settings.max_brightness) {
                brightness = settings.max_brightness;
            }
            else if (z_scaled_brightness < settings.min_brightness) {
                brightness = settings.min_brightness;
            }
            else {
                brightness = static_cast<uint8_t>(z_scaled_brightness);
            }
            output[pixel].brightness = brightness;
        }
    }
}
