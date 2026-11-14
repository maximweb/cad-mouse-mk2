#pragma once

namespace Normalization {
    void apply_normalization_deadzone_isolation(float state[12], float return_state[12], const float translation_limits_max[3], const float translation_limits_min[3]);
}