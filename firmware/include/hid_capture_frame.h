#pragma once

#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

/**
 * @brief One synced capture sample, packed into the 63-byte payload of HID input report 0x20.
 *
 * Fields are little-endian and packed in declaration order (see protocol/PROTOCOL.md).
 * Raw values are 12-bit sensor counts scaled by RAW_COUNTS_PER_MT, so count / 7.7 gives mT.
 * Pose values are the EKF state before normalization, deadzone and isolation; rotation is in
 * radians. Output values are the final normalized axes, where +-32767 is full scale.
 *
 * @note seq is the CoreMailbox raw publication count divided by two, so each step adds one.
 *       timestamp_us is Core 0 micros() at publication and wraps after about 71.6 minutes.
 */
struct HidCaptureFrame {
    static constexpr size_t SIZE = 63;

    /** Set when the EKF dt guard replaced the measured interval with the 1 ms fallback. */
    static constexpr uint8_t FLAG_DT_FALLBACK = 0x01;
    /** Set on the first sample of a capture; its dt is not meaningful. */
    static constexpr uint8_t FLAG_FIRST_SAMPLE = 0x02;
    /** Set on the first frame queued after one or more frames were dropped on a full ring. */
    static constexpr uint8_t FLAG_OVERFLOW = 0x04;
    /** Bits 3-7 of flags count frames modulo 32, so the host can tell how many were lost. */
    static constexpr uint8_t COUNTER_SHIFT = 3;

    /** Full-range sensor scale in counts per mT, matching HallSensorController's default. */
    static constexpr float RAW_COUNTS_PER_MT = 7.7f;

    uint32_t seq;
    uint32_t timestamp_us;
    uint8_t flags;
    int16_t raw[9];
    float pose[6];
    int16_t output[6];

    /**
     * @brief Store the frame counter in the upper flag bits.
     * @param counter Running frame count; only its low 5 bits are kept.
     */
    void setCounter(uint8_t counter)
    {
        flags = static_cast<uint8_t>((flags & ((1u << COUNTER_SHIFT) - 1u)) | (counter << COUNTER_SHIFT));
    }

    /**
     * @brief Serialize the frame into exactly SIZE bytes.
     * @param out Destination buffer of at least SIZE bytes.
     */
    void pack(uint8_t out[SIZE]) const
    {
        size_t at = 0;
        putU32(out, at, seq);
        putU32(out, at, timestamp_us);
        putU8(out, at, flags);
        for (int i = 0; i < 9; ++i) {
            putU16(out, at, static_cast<uint16_t>(raw[i]));
        }
        for (int i = 0; i < 6; ++i) {
            putF32(out, at, pose[i]);
        }
        for (int i = 0; i < 6; ++i) {
            putU16(out, at, static_cast<uint16_t>(output[i]));
        }
    }

    /**
     * @brief Convert a field value in mT to a 16-bit sensor count.
     * @param mT Finite field value in mT. Callers must not pass NaN; failed sensor reads are not published.
     * @return Counts rounded to nearest and clamped to the int16 range.
     */
    static int16_t quantizeRawCounts(float mT)
    {
        return clampToInt16(roundf(mT * RAW_COUNTS_PER_MT));
    }

    /**
     * @brief Quantize a normalized axis to int16 with +-32767 full scale.
     * @param value Finite normalized axis. Values outside [-1, 1] are clamped.
     */
    static int16_t quantizeNormalized(float value)
    {
        if (value > 1.0f) {
            value = 1.0f;
        }
        else if (value < -1.0f) {
            value = -1.0f;
        }
        return static_cast<int16_t>(roundf(value * 32767.0f));
    }

private:
    static int16_t clampToInt16(float value)
    {
        if (value > 32767.0f) {
            return 32767;
        }
        if (value < -32768.0f) {
            return -32768;
        }
        return static_cast<int16_t>(value);
    }

    static void putU8(uint8_t* out, size_t& at, uint8_t value)
    {
        out[at++] = value;
    }

    static void putU16(uint8_t* out, size_t& at, uint16_t value)
    {
        out[at++] = static_cast<uint8_t>(value);
        out[at++] = static_cast<uint8_t>(value >> 8);
    }

    static void putU32(uint8_t* out, size_t& at, uint32_t value)
    {
        for (int shift = 0; shift < 32; shift += 8) {
            out[at++] = static_cast<uint8_t>(value >> shift);
        }
    }

    // Copies the IEEE-754 bit pattern so the wire format does not depend on host float handling.
    static void putF32(uint8_t* out, size_t& at, float value)
    {
        uint32_t bits = 0;
        memcpy(&bits, &value, sizeof(bits));
        putU32(out, at, bits);
    }
};
