#pragma once

#include <atomic>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

/**
 * @brief Single-producer, single-consumer ring of fixed-size frames.
 *
 * Core 1 is the only producer and Core 0 the only consumer. Indices are monotonically
 * increasing counters; slot selection uses modulo Capacity, so Capacity must be a power of
 * two to stay correct across 32-bit wrap. Release/acquire ordering publishes slot contents
 * before the head or tail index that exposes them.
 *
 * @tparam Capacity Number of frames held.
 * @tparam FrameSize Bytes per frame.
 */
template<size_t Capacity, size_t FrameSize>
class SpscFrameRing {
    static_assert(Capacity > 0 && (Capacity & (Capacity - 1)) == 0, "Capacity must be a power of two");

public:
    /**
     * @brief Producer side: copy one frame into the ring.
     * @return false if the ring is full; the frame is not stored.
     */
    bool push(const uint8_t* frame)
    {
        const uint32_t head = m_head.load(std::memory_order_relaxed);
        const uint32_t tail = m_tail.load(std::memory_order_acquire);
        if (head - tail >= Capacity) {
            return false;
        }
        memcpy(m_slots[head % Capacity], frame, FrameSize);
        m_head.store(head + 1u, std::memory_order_release);
        return true;
    }

    /**
     * @brief Consumer side: copy the oldest frame without removing it.
     * @return false if the ring is empty.
     */
    bool front(uint8_t* frame) const
    {
        const uint32_t tail = m_tail.load(std::memory_order_relaxed);
        const uint32_t head = m_head.load(std::memory_order_acquire);
        if (head == tail) {
            return false;
        }
        memcpy(frame, m_slots[tail % Capacity], FrameSize);
        return true;
    }

    /** @brief Consumer side: discard the oldest frame. No effect on an empty ring. */
    void pop()
    {
        const uint32_t tail = m_tail.load(std::memory_order_relaxed);
        const uint32_t head = m_head.load(std::memory_order_acquire);
        if (head != tail) {
            m_tail.store(tail + 1u, std::memory_order_release);
        }
    }

private:
    uint8_t m_slots[Capacity][FrameSize]{};
    std::atomic<uint32_t> m_head{0};
    std::atomic<uint32_t> m_tail{0};
};
