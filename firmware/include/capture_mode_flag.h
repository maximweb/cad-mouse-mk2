#pragma once

#include <stdint.h>

/**
 * @brief Pure encoding of the one-shot "boot into capture mode" request.
 *
 * The request is two 32-bit words stored in watchdog scratch registers, which survive a
 * watchdog reset but not a power cycle. The second word is the complement of the first, so
 * a blank or random register pair cannot match by accident.
 */
namespace CaptureModeFlag {

    constexpr uint32_t MAGIC = 0xCA9B0D13u;

    struct Words {
        uint32_t first;
        uint32_t second;
    };

    inline Words encode()
    {
        return Words{MAGIC, ~MAGIC};
    }

    inline bool isRequested(uint32_t first, uint32_t second)
    {
        return first == MAGIC && second == static_cast<uint32_t>(~MAGIC);
    }

} // namespace CaptureModeFlag
