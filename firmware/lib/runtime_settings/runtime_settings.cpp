#include "runtime_settings.h"

#include "filesystem_manager.h"
#include <LittleFS.h>

namespace {
    constexpr char SETTINGS_PATH[] = "/runtime_settings.bin";
    constexpr uint8_t SETTINGS_MAGIC[3] = {'C', 'M', 'S'};
    constexpr uint8_t SETTINGS_VERSION = 1;
    constexpr uint8_t SETTINGS_FILE_SIZE = 7;
    constexpr uint32_t SAVE_DELAY_MS = 500;

    uint8_t checksum(const uint8_t* data, uint8_t length)
    {
        uint8_t value = 0xA7;
        for (uint8_t i = 0; i < length; ++i) {
            value ^= data[i];
            for (uint8_t bit = 0; bit < 8; ++bit) {
                value = (value & 0x80) ? static_cast<uint8_t>((value << 1) ^ 0x07) : static_cast<uint8_t>(value << 1);
            }
        }
        return value;
    }
}

RuntimeSettings& RuntimeSettings::instance()
{
    static RuntimeSettings settings;
    return settings;
}

bool RuntimeSettings::begin()
{
    m_led_brightness = LED_BRIGHTNESS;
    m_input_glow_enabled = LED_USE_INPUT_GLOW_EFFECT;
    m_dirty = false;
    m_save_error_logged = false;

    if (!FilesystemManager::isReady()) {
        return false;
    }

    if (!LittleFS.exists(SETTINGS_PATH)) {
        m_dirty = true;
        return save();
    }

    if (!load()) {
        Serial.println("Runtime settings file is invalid; keeping config.h defaults without overwriting it.");
        return false;
    }

    return true;
}

void RuntimeSettings::task()
{
    if (!FilesystemManager::isReady() || !m_dirty || millis() - m_last_change_time_ms < SAVE_DELAY_MS) {
        return;
    }

    if (save()) {
        m_save_error_logged = false;
    }
    else if (!m_save_error_logged) {
        Serial.println("Failed to persist runtime settings.");
        m_save_error_logged = true;
    }
}

uint8_t RuntimeSettings::ledBrightness() const
{
    return m_led_brightness;
}

bool RuntimeSettings::inputGlowEnabled() const
{
    return m_input_glow_enabled;
}

RuntimeSettings::SetResult RuntimeSettings::setParameter(uint8_t parameter_id, uint8_t value)
{
    switch (parameter_id) {
        case PARAMETER_LED_BRIGHTNESS:
            if (m_led_brightness != value) {
                m_led_brightness = value;
                mark_dirty();
            }
            return SetResult::APPLIED;

        case PARAMETER_INPUT_GLOW_ENABLED:
            if (value > 1) {
                return SetResult::INVALID_VALUE;
            }
            if (m_input_glow_enabled != (value != 0)) {
                m_input_glow_enabled = value != 0;
                mark_dirty();
            }
            return SetResult::APPLIED;

        default:
            return SetResult::UNKNOWN_PARAMETER;
    }
}

bool RuntimeSettings::load()
{
    if (!FilesystemManager::isReady()) {
        return false;
    }

    File file = LittleFS.open(SETTINGS_PATH, "r");
    if (!file) {
        return false;
    }

    uint8_t data[SETTINGS_FILE_SIZE]{};
    const size_t bytes_read = file.read(data, sizeof(data));
    const bool exact_size = file.size() == sizeof(data);
    file.close();

    if (bytes_read != sizeof(data) || !exact_size || data[0] != SETTINGS_MAGIC[0] || data[1] != SETTINGS_MAGIC[1] || data[2] != SETTINGS_MAGIC[2] || data[3] != SETTINGS_VERSION || data[5] > 1 || checksum(data, SETTINGS_FILE_SIZE - 1) != data[6]) {
        return false;
    }

    m_led_brightness = data[4];
    m_input_glow_enabled = data[5] != 0;
    return true;
}

bool RuntimeSettings::save()
{
    if (!FilesystemManager::isReady()) {
        return false;
    }

    uint8_t data[SETTINGS_FILE_SIZE] = {
      SETTINGS_MAGIC[0],
      SETTINGS_MAGIC[1],
      SETTINGS_MAGIC[2],
      SETTINGS_VERSION,
      m_led_brightness,
      static_cast<uint8_t>(m_input_glow_enabled ? 1 : 0),
      0,
    };
    data[6] = checksum(data, SETTINGS_FILE_SIZE - 1);

    File file = LittleFS.open(SETTINGS_PATH, "w");
    if (!file) {
        return false;
    }

    const size_t bytes_written = file.write(data, sizeof(data));
    file.flush();
    file.close();
    if (bytes_written != sizeof(data)) {
        return false;
    }

    m_dirty = false;
    return true;
}

void RuntimeSettings::mark_dirty()
{
    m_dirty = true;
    m_last_change_time_ms = millis();
}
