"""Maintenance command construction."""


def maintenance_request(action, confirmed):
    commands = {
        "clear-calibration": ("CLEAR_CALIBRATION", True),
        "reset-runtime-defaults": ("RESET_RUNTIME_DEFAULTS", False),
        "format-keep-settings": ("FORMAT_KEEP_SETTINGS", True),
        "factory-reset": ("FACTORY_RESET", True),
    }
    command, requires_confirmation = commands[action]
    if requires_confirmation and not confirmed:
        raise ValueError(f"{action} requires --confirm")
    return f"{command} CONFIRM" if requires_confirmation else command
