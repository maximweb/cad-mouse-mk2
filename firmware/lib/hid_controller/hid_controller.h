#pragma once

#include "config.h"

#include <Adafruit_TinyUSB.h>
#include <Arduino.h>

class HIDController {
public:
    struct ReportAxes {
        int16_t x;
        int16_t y;
        int16_t z;
        int16_t rx;
        int16_t ry;
        int16_t rz;
    };

    struct ReportButtons {
        uint16_t bits;
    };

    bool begin();
    void task();
    void sendReport(float filtered_state[12], uint16_t buttons, bool forceUpdate);

    /// @brief Sends queued capture frames as vendor input reports (ID 0x20), oldest first.
    /// Call only in capture mode; never blocks on the endpoint. Runs on Core 0.
    void sendCaptureFrames();

    /// @brief Sends the next queued capture frame once the host has taken the previous report.
    /// Called from the TinyUSB completion callback on Core 0, possibly in interrupt context.
    void onReportComplete();

    uint32_t get_last_report_time_ms();
    bool getLastAxisReport(ReportAxes& axes, uint32_t& time_ms) const;

private:
    Adafruit_USBD_HID m_hid;

    // Guards the ring's single consumer side: the loop and the completion callback both send.
    volatile bool m_capture_sending{false};

    void sendNextCaptureFrame();

    uint32_t m_last_sent_time_ms{0}; // Timestamp of the last sent report
    ReportAxes m_report_axes;
    ReportAxes m_last_queued_axes{};
    uint32_t m_last_axis_time_ms{0};
    bool m_has_axis_report{false};
    ReportButtons m_report_buttons;

    ReportAxes makeReportAxes(float filtered_state[12], uint16_t axis_limit);
    ReportButtons makeReportButtons(uint16_t buttons);

    bool axesChanged(const ReportAxes& new_axes, const uint32_t now);
    bool buttonsChanged(const ReportButtons& new_buttons);
};