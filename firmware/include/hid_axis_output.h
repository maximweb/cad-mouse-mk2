#pragma once

#include <stdint.h>

namespace HIDAxisOutput {
    inline int16_t scale(float normalized_value, bool inverted, uint16_t limit)
    {
        if (limit == 0) {
            return 0;
        }

        float scaled = normalized_value * static_cast<float>(limit);
        if (inverted) {
            scaled = -scaled;
        }
        if (scaled > limit) {
            scaled = limit;
        }
        else if (scaled < -static_cast<float>(limit)) {
            scaled = -static_cast<float>(limit);
        }
        return static_cast<int16_t>(scaled);
    }
}