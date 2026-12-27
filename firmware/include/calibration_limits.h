#pragma once

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

namespace CalibrationLimits {
    constexpr int VALUE_COUNT = 9; // Bits 0..5: offsets x..rz, bits 6..8: moments 1..3.

    /// The solver clamps to the bounds, so a value on a bound means the fit wanted to go past it.
    inline bool atLimit(float value, float min_bound, float max_bound)
    {
        const float tolerance = 1e-6f;
        return value <= min_bound + tolerance || value >= max_bound - tolerance;
    }

    /// Writes the names of the set bits as a comma-separated list, or "none".
    inline void format(uint16_t mask, char* buffer, size_t size)
    {
        static const char* const NAMES[VALUE_COUNT] = {"x", "y", "z", "rx", "ry", "rz", "moment_1", "moment_2", "moment_3"};
        size_t used = 0;
        snprintf(buffer, size, "none");
        for (int i = 0; i < VALUE_COUNT && used < size; ++i) {
            if (mask & (1u << i)) {
                used += snprintf(buffer + used, size - used, "%s%s", used ? "," : "", NAMES[i]);
            }
        }
    }
}
