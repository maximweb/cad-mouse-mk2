#pragma once

#include <stdint.h>

class DiagnosticSnapshot {
public:
    struct Sensors {
        float values[9]{};
        uint32_t sample_time_ms{0};
        uint32_t read_time_ms{0};
        uint8_t status{0};
        bool has_sample{false};
        bool has_read{false};
    };

    struct Filtered {
        float values[6]{};
        uint32_t sample_time_ms{0};
        bool valid{false};
    };

    void recordSensorRead(const float (&values)[9], uint8_t status, uint32_t now)
    {
        m_sensors.status = status;
        m_sensors.read_time_ms = now;
        m_sensors.has_read = true;
        if (status != 0) {
            return;
        }
        for (int i = 0; i < 9; ++i) {
            m_sensors.values[i] = values[i];
        }
        m_sensors.sample_time_ms = now;
        m_sensors.has_sample = true;
    }

    void recordFiltered(const float (&values)[12], uint32_t now)
    {
        for (int i = 0; i < 6; ++i) {
            m_filtered.values[i] = values[i];
        }
        m_filtered.sample_time_ms = now;
        m_filtered.valid = true;
    }

    const Sensors& sensors() const { return m_sensors; }
    const Filtered& filtered() const { return m_filtered; }

private:
    Sensors m_sensors{};
    Filtered m_filtered{};
};
