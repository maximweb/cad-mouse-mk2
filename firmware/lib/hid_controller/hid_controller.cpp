#include "hid_controller.h"

#include "hid_axis_output.h"
#include "capture_mode.h"
#include "hid_led_master_report.h"
#include "runtime_settings.h"

#include <hardware/sync.h>
#include <string.h>

namespace {
    // Input report ID for capture frames; the host filters on this ID and the vendor usage page.
    constexpr uint8_t CAPTURE_REPORT_ID = 0x20;

    // The TinyUSB completion callback is a free function, so it needs a way to the controller.
    HIDController* capture_sender = nullptr;

    const uint8_t hid_report_descriptor[] = {
      HID_USAGE_PAGE(HID_USAGE_PAGE_DESKTOP),             // USAGE_PAGE (Generic Desktop)
      HID_USAGE(HID_USAGE_DESKTOP_MULTI_AXIS_CONTROLLER), // USAGE (Multi-axis Controller)
      HID_COLLECTION(HID_COLLECTION_APPLICATION),         // COLLECTION (Application)

      HID_COLLECTION(HID_COLLECTION_PHYSICAL),           // COLLECTION (Physical)
      HID_REPORT_ID(0x01)                                // REPORT_ID (1)
      HID_LOGICAL_MIN_N(-HID_REPORT_LOGICAL_LIMIT, 2),   // LOGICAL_MINIMUM
      HID_LOGICAL_MAX_N(HID_REPORT_LOGICAL_LIMIT, 2),    // LOGICAL_MAXIMUM
      HID_USAGE(HID_USAGE_DESKTOP_X),                    // USAGE (X)
      HID_USAGE(HID_USAGE_DESKTOP_Y),                    // USAGE (Y)
      HID_USAGE(HID_USAGE_DESKTOP_Z),                    // USAGE (Z)
      HID_USAGE(HID_USAGE_DESKTOP_RX),                   // USAGE (Rx)
      HID_USAGE(HID_USAGE_DESKTOP_RY),                   // USAGE (Ry)
      HID_USAGE(HID_USAGE_DESKTOP_RZ),                   // USAGE (Rz)
      HID_REPORT_SIZE(16),                               // REPORT_SIZE (16)
      HID_REPORT_COUNT(6),                               // REPORT_COUNT (6)
      HID_INPUT(HID_DATA | HID_VARIABLE | HID_ABSOLUTE), // INPUT (Data,Var,Abs)
      HID_COLLECTION_END,                                // END_COLLECTION

      HID_COLLECTION(HID_COLLECTION_PHYSICAL),            // COLLECTION (Physical)
      HID_REPORT_ID(0x03)                                 // REPORT_ID (3)
      HID_USAGE_PAGE(HID_USAGE_PAGE_BUTTON),              // USAGE_PAGE (Button)
      HID_USAGE_MIN(1),                                   // USAGE_MINIMUM (Button 1)
      HID_USAGE_MAX(2),                                   // USAGE_MAXIMUM (Button 2)
      HID_LOGICAL_MIN(0),                                 // LOGICAL_MINIMUM (0)
      HID_LOGICAL_MAX(1),                                 // LOGICAL_MAXIMUM (1)
      HID_REPORT_SIZE(1),                                 // REPORT_SIZE (1)
      HID_REPORT_COUNT(2),                                // REPORT_COUNT (2)
      HID_INPUT(HID_DATA | HID_VARIABLE | HID_ABSOLUTE),  // INPUT (Data,Var,Abs)
      HID_REPORT_COUNT(14),                               // REPORT_COUNT (14) padding
      HID_INPUT(HID_CONSTANT | HID_ARRAY | HID_ABSOLUTE), // INPUT (Const,Array,Abs)
      HID_COLLECTION_END,                                 // END_COLLECTION

      // Proprietary driver LED feedback: SET_REPORT, Report-ID 4, 1 byte (0x00 off / 0x01 on)
      HID_COLLECTION(HID_COLLECTION_PHYSICAL),            // COLLECTION (Physical)
      HID_REPORT_ID(0x04)                                 // REPORT_ID (4)
      HID_USAGE_PAGE(HID_USAGE_PAGE_LED),                 // USAGE_PAGE (LED)
      HID_USAGE(0x4B),                                    // USAGE (Generic Indicator)
      HID_LOGICAL_MIN(0),                                 // LOGICAL_MINIMUM (0)
      HID_LOGICAL_MAX(1),                                 // LOGICAL_MAXIMUM (1)
      HID_REPORT_SIZE(8),                                 // REPORT_SIZE (8)
      HID_REPORT_COUNT(1),                                // REPORT_COUNT (1)
      HID_OUTPUT(HID_DATA | HID_VARIABLE | HID_ABSOLUTE), // OUTPUT (Data,Var,Abs)
      HID_COLLECTION_END,                                 // END_COLLECTION

      HID_COLLECTION_END, // END_COLLECTION
    };

    // Appended after the standard descriptor only in capture mode, so normal boots are unchanged.
    // One vendor input report of 63 payload bytes fits the 64-byte full-speed interrupt packet with its report ID.
    const uint8_t capture_report_descriptor_extra[] = {
      HID_USAGE_PAGE_N(HID_USAGE_PAGE_VENDOR, 2), // USAGE_PAGE (Vendor Defined 0xFF00)
      HID_USAGE(0x01),                            // USAGE (Vendor Usage 1)
      HID_COLLECTION(HID_COLLECTION_APPLICATION), // COLLECTION (Application)
      HID_REPORT_ID(CAPTURE_REPORT_ID)            // REPORT_ID (0x20)
      HID_LOGICAL_MIN(0),                         // LOGICAL_MINIMUM (0)
      HID_LOGICAL_MAX_N(255, 2),                  // LOGICAL_MAXIMUM (255)
      HID_REPORT_SIZE(8),                         // REPORT_SIZE (8)
      HID_REPORT_COUNT(HidCaptureFrame::SIZE),    // REPORT_COUNT (63)
      HID_INPUT(HID_DATA | HID_VARIABLE | HID_ABSOLUTE), // INPUT (Data,Var,Abs)
      HID_COLLECTION_END,                         // END_COLLECTION
    };

    uint8_t capture_report_descriptor[sizeof(hid_report_descriptor) + sizeof(capture_report_descriptor_extra)];

    void set_report_callback(uint8_t report_id, hid_report_type_t report_type, uint8_t const* buffer, uint16_t bufsize)
    {
        uint8_t enabled = 0;
        if (!HIDLedMasterReport::parse(report_id, report_type == HID_REPORT_TYPE_OUTPUT, buffer, bufsize, enabled)) {
            return;
        }

        RuntimeSettings::instance().setParameter(RuntimeSettingsParameter::Key::MASTER_ENABLED, enabled);
    }
}

bool HIDController::begin()
{
    if (!TinyUSBDevice.isInitialized()) {
        if (!TinyUSBDevice.begin(0)) {
            return false; // Failed to initialize TinyUSBDevice
        }
    }

    // Initialize the HID device with the report descriptor
    if (CaptureMode::active()) {
        memcpy(capture_report_descriptor, hid_report_descriptor, sizeof(hid_report_descriptor));
        memcpy(capture_report_descriptor + sizeof(hid_report_descriptor), capture_report_descriptor_extra, sizeof(capture_report_descriptor_extra));
        m_hid.setReportDescriptor(capture_report_descriptor, sizeof(capture_report_descriptor));
    }
    else {
        m_hid.setReportDescriptor(hid_report_descriptor, sizeof(hid_report_descriptor));
    }
    m_hid.setPollInterval(1); // Force 1000Hz polling to catch data changes ranging from 2ms (RP2350) to 6ms (RP2040)
    m_hid.setReportCallback(nullptr, set_report_callback);
    if (!m_hid.begin()) {
        return false;
    }

    // If already enumerated, additional class driverr begin() e.g msc, hid, midi won't take effect until re-enumeration
    if (TinyUSBDevice.mounted()) {
        TinyUSBDevice.detach();
        delay(10);
        TinyUSBDevice.attach();
    }

    m_report_axes.x = 0;
    m_report_axes.y = 0;
    m_report_axes.z = 0;
    m_report_axes.rz = 0;
    m_report_axes.rx = 0;
    m_report_axes.ry = 0;

    m_report_buttons.bits = 0;

    return true;
}

void HIDController::task()
{
    TinyUSBDevice.task();
}

void HIDController::sendReport(float filtered_state[12], uint16_t buttons, bool forceUpdate)
{
    // Send HID report
    task(); // Ensure TinyUSBDevice task is called to handle USB events

    // Skip sending if not mounted
    if (!TinyUSBDevice.mounted()) {
        return;
    }

    // Remote wakeup
    if (TinyUSBDevice.suspended() && buttons) {
        // Wake up host if we are in suspend mode
        // and REMOTE_WAKEUP feature is enabled by host
        TinyUSBDevice.remoteWakeup();
    }

    if (!m_hid.ready()) {
        return; // HID device not ready to send report
    }

    const uint32_t now = millis();

    // Button report only sent when changed
    ReportButtons new_buttons = makeReportButtons(buttons);
    bool buttons_changed = buttonsChanged(new_buttons);
    if (buttons_changed) {
        m_report_buttons = new_buttons;
        m_hid.sendReport(0x03, &m_report_buttons, sizeof(m_report_buttons));
        task();
        m_last_sent_time_ms = now; // Update the timestamp of the last sent report
    }

    const uint16_t axis_limit = RuntimeSettings::instance().snapshot().axis_limit;
    ReportAxes new_axes = makeReportAxes(filtered_state, axis_limit);
    if (!axesChanged(new_axes, now) && !forceUpdate) {
        return;
    }

    // Sent axes report
    m_report_axes = new_axes;
    if (m_hid.sendReport(0x01, &m_report_axes, sizeof(m_report_axes))) {
        m_last_queued_axes = m_report_axes;
        m_last_axis_time_ms = now;
        m_has_axis_report = true;
    }
    task();

    m_last_sent_time_ms = now; // Update the timestamp of the last sent report
}

void HIDController::sendCaptureFrames()
{
    task(); // Ensure TinyUSBDevice task is called to handle USB events
    if (!TinyUSBDevice.mounted()) {
        return;
    }

    // This only starts the stream (or restarts it after the ring ran empty). Sending once per loop
    // iteration cannot keep up, so each completed report queues the next one.
    capture_sender = this;
    sendNextCaptureFrame();
}

void HIDController::onReportComplete()
{
    sendNextCaptureFrame();
}

void HIDController::sendNextCaptureFrame()
{
    // Never wait: whoever holds the flag is already sending, and the loop retries anyway.
    // Interrupts off instead of an atomic test-and-set, which the RP2040 does not have.
    const uint32_t interrupts = save_and_disable_interrupts();
    const bool busy = m_capture_sending;
    m_capture_sending = true;
    restore_interrupts(interrupts);
    if (busy) {
        return;
    }

    // A frame is only removed after the endpoint accepted it, so a busy endpoint never loses data.
    uint8_t frame[HidCaptureFrame::SIZE];
    if (m_hid.ready() && CaptureMode::peekFrame(frame) && m_hid.sendReport(CAPTURE_REPORT_ID, frame, HidCaptureFrame::SIZE)) {
        CaptureMode::popFrame();
    }

    m_capture_sending = false;
}

uint32_t HIDController::get_last_report_time_ms()
{
    return m_last_sent_time_ms;
}

bool HIDController::getLastAxisReport(ReportAxes& axes, uint32_t& time_ms) const
{
    if (!m_has_axis_report) {
        return false;
    }
    axes = m_last_queued_axes;
    time_ms = m_last_axis_time_ms;
    return true;
}

HIDController::ReportAxes HIDController::makeReportAxes(float filtered_state[12], uint16_t axis_limit)
{
    // Seems like some software prefers
    // y-axis points towards the user
    // z-axis points downwards
    ReportAxes report_axes;
    report_axes.x = HIDAxisOutput::scale(filtered_state[0], false, axis_limit);
    report_axes.y = HIDAxisOutput::scale(filtered_state[1], true, axis_limit);
    report_axes.z = HIDAxisOutput::scale(filtered_state[2], true, axis_limit);
    report_axes.rx = HIDAxisOutput::scale(filtered_state[3], false, axis_limit);
    report_axes.ry = HIDAxisOutput::scale(filtered_state[4], true, axis_limit);
    report_axes.rz = HIDAxisOutput::scale(filtered_state[5], true, axis_limit);
    return report_axes;
}

HIDController::ReportButtons HIDController::makeReportButtons(uint16_t buttons)
{
    ReportButtons report_buttons;
    report_buttons.bits = buttons & 0x0003;
    return report_buttons;
}

bool HIDController::axesChanged(const ReportAxes& new_axes, const uint32_t now)
{
    if (new_axes.x != m_report_axes.x ||   //
        new_axes.y != m_report_axes.y ||   //
        new_axes.z != m_report_axes.z ||   //
        new_axes.rx != m_report_axes.rx || //
        new_axes.ry != m_report_axes.ry || //
        new_axes.rz != m_report_axes.rz) {
        return true;
    }
    else if (now - m_last_sent_time_ms > 50 && (new_axes.x != 0 ||  //
                                                new_axes.y != 0 ||  //
                                                new_axes.z != 0 ||  //
                                                new_axes.rx != 0 || //
                                                new_axes.ry != 0 || //
                                                new_axes.rz != 0)) {
        return true;
    }
    return false;
}

bool HIDController::buttonsChanged(const ReportButtons& new_buttons)
{
    return new_buttons.bits != m_report_buttons.bits;
}

extern "C" void tud_hid_report_complete_cb(uint8_t, uint8_t const*, uint16_t)
{
    if (CaptureMode::active() && capture_sender != nullptr) {
        capture_sender->onReportComplete();
    }
}
