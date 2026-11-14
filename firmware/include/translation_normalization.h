#pragma once

namespace TranslationNormalization {
    inline float scale(float value, float direction, float positive_limit, float negative_limit)
    {
        return value / (direction < 0.0f ? negative_limit : positive_limit);
    }
}