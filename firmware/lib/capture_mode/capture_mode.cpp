#include "capture_mode.h"

#include "capture_mode_flag.h"
#include "hid_capture_ring.h"

#include <hardware/structs/watchdog.h>

namespace CaptureMode {
    namespace {
        // 64 frames of 63 bytes is about 4 KiB, roughly 0.2 s of backlog at the RP2350 rate.
        constexpr size_t RING_CAPACITY = 64;

        SpscFrameRing<RING_CAPACITY, HidCaptureFrame::SIZE> g_ring;
        volatile bool g_active = false;
        bool g_overflow_pending = false; // Core 1 only
        uint8_t g_frame_counter = 0;     // Core 1 only
    }

    void begin()
    {
        // Clear before anything else so the request can never apply twice.
        const bool requested = CaptureModeFlag::isRequested(watchdog_hw->scratch[0], watchdog_hw->scratch[1]);
        watchdog_hw->scratch[0] = 0;
        watchdog_hw->scratch[1] = 0;
        g_active = requested;
    }

    bool active()
    {
        return g_active;
    }

    void requestRebootIntoCapture()
    {
        const CaptureModeFlag::Words words = CaptureModeFlag::encode();
        watchdog_hw->scratch[0] = words.first;
        watchdog_hw->scratch[1] = words.second;
    }

    void publishFrame(HidCaptureFrame frame)
    {
        if (g_overflow_pending) {
            frame.flags |= HidCaptureFrame::FLAG_OVERFLOW;
        }
        // Counts dropped frames too, so a full ring shows up as a gap on the host.
        frame.setCounter(g_frame_counter++);
        uint8_t bytes[HidCaptureFrame::SIZE];
        frame.pack(bytes);
        g_overflow_pending = !g_ring.push(bytes);
    }

    bool peekFrame(uint8_t out[HidCaptureFrame::SIZE])
    {
        return g_ring.front(out);
    }

    void popFrame()
    {
        g_ring.pop();
    }

} // namespace CaptureMode
