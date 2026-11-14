#pragma once

#include <stddef.h>
#include <stdint.h>

namespace HIDLedMasterReport {
    constexpr uint8_t REPORT_ID = 0x04;

    inline bool parse(uint8_t report_id, bool is_output_report, const uint8_t* buffer, size_t length, uint8_t& enabled)
    {
        if (report_id != REPORT_ID || !is_output_report || buffer == nullptr || length != 1 || buffer[0] > 1) {
            return false;
        }

        enabled = buffer[0];
        return true;
    }
}
