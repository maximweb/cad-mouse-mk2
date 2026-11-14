#include "filesystem_manager.h"

#include "config.h"

#include <Arduino.h>
#include <LittleFS.h>

#if DEBUG_FILESYSTEM_MANAGER_SERIAL
#define FILESYSTEM_LOG_PRINTLN(...) Serial.println(__VA_ARGS__)
#else
#define FILESYSTEM_LOG_PRINTLN(...) \
    do {                             \
    } while (0)
#endif

namespace {
    bool filesystem_ready = false;
}

bool FilesystemManager::begin()
{
    if (filesystem_ready) {
        FILESYSTEM_LOG_PRINTLN("FilesystemManager: filesystem already mounted");
        return true;
    }

    FILESYSTEM_LOG_PRINTLN("FilesystemManager: mounting LittleFS");
    if (!LittleFS.setConfig(LittleFSConfig(false))) {
        Serial.println("Failed to configure LittleFS for non-formatting mount.");
        return false;
    }

    filesystem_ready = LittleFS.begin();
    if (!filesystem_ready) {
        Serial.println("Failed to mount LittleFS; existing data was not formatted.");
    }
    else {
        FILESYSTEM_LOG_PRINTLN("FilesystemManager: LittleFS mounted");
    }
    return filesystem_ready;
}

bool FilesystemManager::isReady()
{
    return filesystem_ready;
}

bool FilesystemManager::format()
{
    FILESYSTEM_LOG_PRINTLN("FilesystemManager: formatting LittleFS");
    if (filesystem_ready) {
        LittleFS.end();
        filesystem_ready = false;
    }

    if (!LittleFS.setConfig(LittleFSConfig(false))) {
        Serial.println("Failed to configure LittleFS before formatting.");
        return false;
    }

    if (!LittleFS.format()) {
        Serial.println("Failed to format LittleFS.");
        return false;
    }

    FILESYSTEM_LOG_PRINTLN("FilesystemManager: format complete");
    return begin();
}