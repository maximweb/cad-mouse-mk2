#pragma once

#include <stdint.h>

#include "hid_capture_frame.h"

/**
 * @brief Capture-mode state shared by Core 0 (HID output) and Core 1 (frame production).
 *
 * The boot request is consumed once per power cycle, so any later reset returns the device to
 * normal operation. Frame transport is a single-producer, single-consumer ring: Core 1 calls
 * publishFrame(), and Core 0 calls peekFrame() followed by popFrame() after a successful send.
 */
namespace CaptureMode {

    /**
     * @brief Read and clear the boot request. Call first in setup(), before the HID descriptor is chosen.
     */
    void begin();

    /** @brief True when this boot is in capture mode. */
    bool active();

    /**
     * @brief Store the boot request so the next boot selects capture mode.
     * @note The caller must reset the chip afterwards; this function does not reboot.
     */
    void requestRebootIntoCapture();

    /**
     * @brief Core 1 only: pack and queue one frame. Drops the frame when the ring is full and
     *        marks the next queued frame with FLAG_OVERFLOW.
     */
    void publishFrame(HidCaptureFrame frame);

    /** @brief Core 0 only: copy the oldest queued frame without removing it. */
    bool peekFrame(uint8_t out[HidCaptureFrame::SIZE]);

    /** @brief Core 0 only: remove the oldest queued frame. */
    void popFrame();

} // namespace CaptureMode
